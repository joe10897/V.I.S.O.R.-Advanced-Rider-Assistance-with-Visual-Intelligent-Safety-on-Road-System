#!/usr/bin/env python3
"""Unified V.I.S.O.R. 2.0 deployer for Raspberry Pi 5 and Pi Zero 2W.

Streams an in-memory tar.gz archive over a single non-interactive SSH pipe
with SHA-256 verification, automatic ProxyJump (-J) relay through Pi 5 for
Pi Zero 2W, optional systemd unit installation, and post-deploy health checks.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST_PATH = DEFAULT_REPO_ROOT / "deploy" / "manifest.json"


def load_manifest(manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(manifest_path) if manifest_path else DEFAULT_MANIFEST_PATH
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "targets" not in data or not isinstance(data["targets"], dict):
        raise ValueError(f"Invalid manifest structure in {path}")
    return data


def resolve_files(
    manifest: Dict[str, Any],
    target: str,
    with_models: bool = False,
    install_service: bool = False,
) -> List[str]:
    cfg = manifest["targets"][target]
    seen = set()
    ordered: List[str] = []
    candidates: List[str] = list(cfg.get("code_files", []))
    if with_models:
        candidates.extend(cfg.get("model_files", []))
    if install_service and cfg.get("service_file"):
        candidates.append(cfg["service_file"])
    for rel in candidates:
        posix_rel = rel.replace("\\", "/")
        if posix_rel not in seen:
            seen.add(posix_rel)
            ordered.append(posix_rel)
    return ordered


def build_tar_gz_bytes(repo_root: Path, rel_paths: List[str]) -> Tuple[bytes, Dict[str, str]]:
    """Pack selected repo-relative files into an in-memory tar.gz with POSIX paths."""
    root = Path(repo_root).resolve()
    buf = io.BytesIO()
    sha256_map: Dict[str, str] = {}

    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in rel_paths:
            posix_rel = rel.replace("\\", "/")
            full_path = root / Path(*posix_rel.split("/"))
            if not full_path.is_file():
                raise FileNotFoundError(f"Deployment file missing: {full_path}")
            payload = full_path.read_bytes()
            sha256_map[posix_rel] = hashlib.sha256(payload).hexdigest()

            info = tarfile.TarInfo(name=posix_rel)
            info.size = len(payload)
            info.mode = 0o755 if posix_rel.endswith(".sh") else 0o644
            tf.addfile(info, io.BytesIO(payload))

    return buf.getvalue(), sha256_map


def build_ssh_cmd(
    user: str,
    host: str,
    remote_cmd: str,
    timeout: int = 3,
    relay_jump: Optional[str] = None,
) -> List[str]:
    """Construct a non-interactive OpenSSH command (never uses -t)."""
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        f"ConnectTimeout={timeout}",
    ]
    if relay_jump:
        cmd.extend(["-J", relay_jump])
    cmd.append(f"{user}@{host}")
    cmd.append(remote_cmd)
    return cmd


def probe_ssh(
    user: str,
    host: str,
    timeout: int = 2,
    relay_jump: Optional[str] = None,
) -> bool:
    cmd = build_ssh_cmd(user, host, "echo VISOR_OK", timeout=timeout, relay_jump=relay_jump)
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 4,
        )
        return res.returncode == 0 and "VISOR_OK" in res.stdout
    except Exception:
        return False


def deploy_via_ssh(
    user: str,
    host: str,
    remote_dir: str,
    tar_bytes: bytes,
    chmod_files: List[str],
    service: str,
    service_file: Optional[str] = None,
    install_service: bool = False,
    relay_jump: Optional[str] = None,
    timeout: int = 5,
) -> subprocess.CompletedProcess:
    q_dir = shlex.quote(remote_dir)
    steps = [f"mkdir -p {q_dir}", f"tar -xzf - -C {q_dir}"]
    for rel in chmod_files:
        steps.append(f"chmod +x {shlex.quote(remote_dir.rstrip('/') + '/' + rel)}")
    if install_service and service_file:
        src_unit = shlex.quote(remote_dir.rstrip("/") + "/" + service_file)
        dst_unit = shlex.quote(f"/etc/systemd/system/{service}")
        steps.append(f"sudo cp {src_unit} {dst_unit}")
        steps.append("sudo systemctl daemon-reload")
        steps.append(f"sudo systemctl enable {shlex.quote(service)}")
    if service:
        steps.append(f"sudo systemctl restart {shlex.quote(service)}")

    remote_cmd = " && ".join(steps)
    ssh_cmd = build_ssh_cmd(user, host, remote_cmd, timeout=timeout, relay_jump=relay_jump)
    return subprocess.run(
        ssh_cmd,
        input=tar_bytes,
        capture_output=True,
        timeout=max(30, timeout * 10),
    )


def check_service_health(
    user: str,
    host: str,
    service: str,
    relay_jump: Optional[str] = None,
    timeout: int = 5,
) -> Tuple[bool, str]:
    q_svc = shlex.quote(service)
    remote_cmd = (
        f"systemctl is-active {q_svc}; "
        f"sudo journalctl -u {q_svc} -n 10 --no-pager 2>/dev/null || true"
    )
    ssh_cmd = build_ssh_cmd(user, host, remote_cmd, timeout=timeout, relay_jump=relay_jump)
    res = subprocess.run(
        ssh_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout + 10,
    )
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    is_active = bool(lines and lines[0] == "active")
    return is_active, res.stdout.strip() or res.stderr.strip()


def _select_host(
    user: str,
    candidates: List[str],
    relay_jump: Optional[str] = None,
    timeout: int = 2,
) -> Optional[str]:
    for host in candidates:
        if probe_ssh(user, host, timeout=timeout, relay_jump=relay_jump):
            return host
    return None


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Unified V.I.S.O.R. 2.0 Deployer")
    parser.add_argument("--target", choices=["pi5", "pizero", "all"], default="all")
    parser.add_argument("--code-only", action="store_true", help="Exclude AI model weights (default unless --with-models)")
    parser.add_argument("--with-models", action="store_true", help="Include AI model weight files")
    parser.add_argument("--install-service", action="store_true", help="Install/update systemd unit under /etc/systemd/system/")
    parser.add_argument("--dry-run", action="store_true", help="Validate manifest, pack tar.gz, print SHA-256, do not connect")
    parser.add_argument("--pi5-host", type=str, default=None, help="Explicit Pi 5 host/IP")
    parser.add_argument("--pizero-host", type=str, default=None, help="Explicit Pi Zero 2W host/IP")
    parser.add_argument("--no-relay", action="store_true", help="Disable ProxyJump relay through Pi 5 for Pi Zero 2W")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH, help="Path to deploy manifest JSON")
    args = parser.parse_args(argv)

    with_models = bool(args.with_models and not args.code_only)
    manifest = load_manifest(args.manifest)
    targets = ["pi5", "pizero"] if args.target == "all" else [args.target]

    print("==================================================")
    print(f"  V.I.S.O.R. 2.0 Unified Deployer (target={args.target})")
    print("==================================================")

    pi5_connected_host: Optional[str] = None
    for target in targets:
        cfg = manifest["targets"][target]
        files = resolve_files(manifest, target, with_models=with_models, install_service=args.install_service)
        tar_bytes, sha_map = build_tar_gz_bytes(DEFAULT_REPO_ROOT, files)
        print(f"\n[{target}] Packed {len(files)} files ({len(tar_bytes):,} bytes tar.gz)")
        if args.dry_run:
            for rel, digest in sha_map.items():
                print(f"    {digest[:12]}  {rel}")
            continue

        user = cfg["user"]
        override = args.pi5_host if target == "pi5" else args.pizero_host
        candidates = [override] if override else list(cfg.get("default_hosts", []))

        relay_jump: Optional[str] = None
        host = _select_host(user, candidates, relay_jump=None)
        if not host and target == "pizero" and not args.no_relay:
            pi5_cfg = manifest["targets"]["pi5"]
            if not pi5_connected_host:
                pi5_candidates = [args.pi5_host] if args.pi5_host else list(pi5_cfg.get("default_hosts", []))
                pi5_connected_host = _select_host(pi5_cfg["user"], pi5_candidates)
            if pi5_connected_host:
                relay_jump = f"{pi5_cfg['user']}@{pi5_connected_host}"
                print(f"[pizero] Direct SSH unreachable; retrying via ProxyJump {relay_jump}")
                host = _select_host(user, candidates, relay_jump=relay_jump)

        if not host:
            print(f"[-] Could not reach {target} (tried: {', '.join(candidates)})")
            return 1

        if target == "pi5":
            pi5_connected_host = host

        print(f"[{target}] Deploying to {user}@{host}:{cfg['remote_dir']} (relay={relay_jump or 'direct'})...")
        res = deploy_via_ssh(
            user=user,
            host=host,
            remote_dir=cfg["remote_dir"],
            tar_bytes=tar_bytes,
            chmod_files=list(cfg.get("executable_files", [])),
            service=cfg.get("service", ""),
            service_file=cfg.get("service_file"),
            install_service=args.install_service,
            relay_jump=relay_jump,
        )
        if res.returncode != 0:
            err_txt = res.stderr.decode("utf-8", errors="replace").strip()
            print(f"[-] Deploy failed for {target}: {err_txt}")
            return res.returncode

        healthy, detail = check_service_health(user, host, cfg["service"], relay_jump=relay_jump)
        if not healthy:
            print(f"[-] Health check failed for {target} ({cfg['service']}):\n{detail}")
            return 2
        print(f"[+] {target} deployed & {cfg['service']} is ACTIVE!")

    print("\n[+] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
