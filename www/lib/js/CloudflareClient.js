(function (global) {
    'use strict';

    var TOKEN_KEY = 'visor_cf_token';
    var USER_KEY = 'visor_cf_user';

    function safeJsonParse(raw) {
        try {
            return JSON.parse(raw);
        } catch (_) {
            return null;
        }
    }

    function normalizeError(err, fallbackMsg) {
        if (!err) return null;
        if (typeof err === 'string') return { message: err };
        if (err.message) return { message: err.message, code: err.code };
        return { message: fallbackMsg || 'Unknown error' };
    }

    function createClient(workerUrl, options) {
        var baseUrl = String(workerUrl || '').replace(/\/+$/, '');
        var fetchImpl = (options && options.fetch) || global.fetch.bind(global);
        var listeners = [];
        var channels = [];

        function getStoredSession() {
            var token = global.localStorage ? global.localStorage.getItem(TOKEN_KEY) : null;
            var userRaw = global.localStorage ? global.localStorage.getItem(USER_KEY) : null;
            var user = userRaw ? safeJsonParse(userRaw) : null;
            if (!token || !user) return null;
            return { access_token: token, user: user };
        }

        function setStoredSession(session) {
            if (!global.localStorage) return;
            if (session && session.access_token && session.user) {
                global.localStorage.setItem(TOKEN_KEY, session.access_token);
                global.localStorage.setItem(USER_KEY, JSON.stringify(session.user));
            } else {
                global.localStorage.removeItem(TOKEN_KEY);
                global.localStorage.removeItem(USER_KEY);
            }
        }

        function emitAuthEvent(event, session) {
            for (var i = 0; i < listeners.length; i++) {
                try {
                    listeners[i](event, session);
                } catch (e) {
                    console.error('[CloudflareClient] auth listener error:', e);
                }
            }
        }

        async function requestJson(path, init) {
            var headers = Object.assign({ 'Content-Type': 'application/json' }, (init && init.headers) || {});
            var stored = getStoredSession();
            var hasAuthHeader = Object.keys(headers).some(function (k) {
                return k.toLowerCase() === 'authorization' && headers[k] !== undefined && headers[k] !== null && headers[k] !== '';
            });
            if (stored && stored.access_token && !hasAuthHeader) {
                headers.Authorization = 'Bearer ' + stored.access_token;
            }
            var res = await fetchImpl(baseUrl + path, Object.assign({}, init, { headers: headers }));
            var text = await res.text();
            var parsed = safeJsonParse(text);
            if (!parsed) {
                return {
                    ok: res.ok,
                    status: res.status,
                    json: { error: { message: 'HTTP ' + res.status + ' non-JSON response' } }
                };
            }
            return { ok: res.ok, status: res.status, json: parsed };
        }

        var auth = {
            getSession: async function () {
                var stored = getStoredSession();
                if (!stored) return { data: { session: null }, error: null };
                try {
                    var res = await requestJson('/api/auth/session', { method: 'GET' });
                    if (res.status === 401) {
                        setStoredSession(null);
                        return { data: { session: null }, error: null };
                    }
                    var serverSession = res.json && res.json.data && res.json.data.session;
                    if (serverSession && serverSession.user) {
                        var merged = { access_token: stored.access_token, user: serverSession.user };
                        setStoredSession(merged);
                        return { data: { session: merged }, error: null };
                    }
                    return { data: { session: stored }, error: null };
                } catch (_) {
                    return { data: { session: stored }, error: null };
                }
            },

            getUser: async function () {
                var s = await auth.getSession();
                return { data: { user: s.data.session ? s.data.session.user : null }, error: s.error };
            },

            onAuthStateChange: function (callback) {
                var unsubscribed = false;
                var initTimer = null;
                if (typeof callback === 'function') {
                    listeners.push(callback);
                    initTimer = setTimeout(async function () {
                        initTimer = null;
                        if (unsubscribed) return;
                        var res = await auth.getSession();
                        if (unsubscribed) return;
                        callback('INITIAL_SESSION', res.data.session);
                    }, 0);
                }
                return {
                    data: {
                        subscription: {
                            unsubscribe: function () {
                                unsubscribed = true;
                                if (initTimer !== null) {
                                    clearTimeout(initTimer);
                                    initTimer = null;
                                }
                                listeners = listeners.filter(function (fn) { return fn !== callback; });
                            }
                        }
                    }
                };
            },

            signInWithPassword: async function (credentials) {
                try {
                    var payload = {
                        email: credentials && credentials.email,
                        username: credentials && credentials.username,
                        password: credentials && credentials.password
                    };
                    var res = await requestJson('/api/auth/login', {
                        method: 'POST',
                        body: JSON.stringify(payload)
                    });
                    if (!res.ok || (res.json && res.json.error)) {
                        return {
                            data: { user: null, session: null },
                            error: normalizeError(res.json && res.json.error, 'Login failed')
                        };
                    }
                    var session = res.json.data && res.json.data.session;
                    var user = res.json.data && res.json.data.user;
                    if (session && user) {
                        setStoredSession(session);
                        emitAuthEvent('SIGNED_IN', session);
                    }
                    return { data: { user: user || null, session: session || null }, error: null };
                } catch (e) {
                    return { data: { user: null, session: null }, error: normalizeError(e, 'Network error during login') };
                }
            },

            signUp: async function (credentials) {
                try {
                    var payload = {
                        email: credentials && credentials.email,
                        password: credentials && credentials.password,
                        options: credentials && credentials.options
                    };
                    var res = await requestJson('/api/auth/signup', {
                        method: 'POST',
                        body: JSON.stringify(payload)
                    });
                    if (!res.ok || (res.json && res.json.error)) {
                        return {
                            data: { user: null, session: null },
                            error: normalizeError(res.json && res.json.error, 'Signup failed')
                        };
                    }
                    var session = res.json.data && res.json.data.session;
                    var user = res.json.data && res.json.data.user;
                    if (session && user) {
                        setStoredSession(session);
                        emitAuthEvent('SIGNED_IN', session);
                    }
                    return {
                        data: {
                            user: user || null,
                            session: session || null
                        },
                        error: null
                    };
                } catch (e) {
                    return { data: { user: null, session: null }, error: normalizeError(e, 'Network error during signup') };
                }
            },

            signOut: async function () {
                setStoredSession(null);
                try {
                    await requestJson('/api/auth/logout', { method: 'POST', body: '{}' });
                } catch (_) {
                    // Best-effort server signout; local JWT already cleared
                }
                emitAuthEvent('SIGNED_OUT', null);
                return { error: null };
            }
        };

        function createQueryBuilder(table) {
            var state = {
                op: 'select',
                columns: '*',
                head: false,
                count: undefined,
                rows: undefined,
                onConflict: undefined,
                values: undefined,
                filters: [],
                order: undefined,
                limit: undefined,
                maybeSingle: false
            };

            function execute() {
                return requestJson('/api/db/' + encodeURIComponent(table) + '/query', {
                    method: 'POST',
                    body: JSON.stringify(state)
                }).then(function (res) {
                    if (!res.ok || (res.json && res.json.error)) {
                        return {
                            data: null,
                            count: null,
                            error: normalizeError(res.json && res.json.error, 'Database query failed')
                        };
                    }
                    return {
                        data: res.json.data !== undefined ? res.json.data : null,
                        count: res.json.count !== undefined ? res.json.count : null,
                        error: null
                    };
                }).catch(function (err) {
                    return { data: null, count: null, error: normalizeError(err, 'Network request failed') };
                });
            }

            var builder = {
                select: function (columns, opts) {
                    if (state.op === 'select') {
                        state.columns = columns || '*';
                    }
                    if (opts && opts.count) state.count = opts.count;
                    if (opts && opts.head) state.head = true;
                    return builder;
                },
                insert: function (rows) {
                    state.op = 'insert';
                    state.rows = Array.isArray(rows) ? rows : [rows];
                    return builder;
                },
                upsert: function (rows, opts) {
                    state.op = 'upsert';
                    state.rows = Array.isArray(rows) ? rows : [rows];
                    if (opts && opts.onConflict) state.onConflict = opts.onConflict;
                    return builder;
                },
                update: function (values) {
                    state.op = 'update';
                    state.values = values || {};
                    return builder;
                },
                delete: function () {
                    state.op = 'delete';
                    return builder;
                },
                eq: function (col, val) {
                    state.filters.push({ col: col, op: 'eq', val: val });
                    return builder;
                },
                neq: function (col, val) {
                    state.filters.push({ col: col, op: 'neq', val: val });
                    return builder;
                },
                gt: function (col, val) {
                    state.filters.push({ col: col, op: 'gt', val: val });
                    return builder;
                },
                gte: function (col, val) {
                    state.filters.push({ col: col, op: 'gte', val: val });
                    return builder;
                },
                lt: function (col, val) {
                    state.filters.push({ col: col, op: 'lt', val: val });
                    return builder;
                },
                lte: function (col, val) {
                    state.filters.push({ col: col, op: 'lte', val: val });
                    return builder;
                },
                filter: function (col, op, val) {
                    state.filters.push({ col: col, op: op, val: val });
                    return builder;
                },
                order: function (col, opts) {
                    state.order = { col: col, ascending: !(opts && opts.ascending === false) };
                    return builder;
                },
                limit: function (n) {
                    state.limit = n;
                    return builder;
                },
                maybeSingle: function () {
                    state.maybeSingle = true;
                    return builder;
                },
                single: function () {
                    state.maybeSingle = true;
                    return builder;
                },
                then: function (onFulfilled, onRejected) {
                    return execute().then(onFulfilled, onRejected);
                },
                catch: function (onRejected) {
                    return execute().catch(onRejected);
                }
            };

            return builder;
        }

        var functions = {
            invoke: async function (fnName, opts) {
                try {
                    var body = (opts && opts.body) || {};
                    var res = await requestJson('/api/functions/' + encodeURIComponent(fnName), {
                        method: 'POST',
                        body: JSON.stringify(body)
                    });
                    if (!res.ok || (res.json && res.json.error)) {
                        return {
                            data: null,
                            error: normalizeError(res.json && res.json.error, 'Function invoke failed')
                        };
                    }
                    return { data: res.json, error: null };
                } catch (e) {
                    return { data: null, error: normalizeError(e, 'Network error invoking function') };
                }
            }
        };

        function channel(name) {
            var subs = [];
            var timerId = null;
            var active = true;

            async function pollTable(sub) {
                if (!active) return;
                var stored = getStoredSession();
                var q = createQueryBuilder(sub.table).select('*').order('id', { ascending: false }).limit(50);
                if (stored && stored.user && stored.user.id) {
                    q = q.eq('user_id', stored.user.id);
                }
                var res = await q;
                if (!active || res.error || !Array.isArray(res.data)) return;

                var prevMap = sub.snapshot;
                var nextMap = {};
                for (var i = 0; i < res.data.length; i++) {
                    var row = res.data[i];
                    var pk = row.id !== undefined ? String(row.id) : JSON.stringify(row);
                    nextMap[pk] = row;
                }

                if (prevMap !== null) {
                    var wantedEvent = String(sub.event || '*').toUpperCase();
                    var eventMatches = function (evType) {
                        return wantedEvent === '*' || wantedEvent === evType;
                    };
                    var keys = Object.keys(nextMap);
                    for (var k = 0; k < keys.length; k++) {
                        var idKey = keys[k];
                        var curRow = nextMap[idKey];
                        var oldRow = prevMap[idKey];
                        if (!oldRow) {
                            if (eventMatches('INSERT')) {
                                sub.callback({ eventType: 'INSERT', new: curRow, old: {} });
                            }
                        } else if (
                            oldRow.status !== curRow.status ||
                            oldRow.contact_name !== curRow.contact_name ||
                            oldRow.line_user_id !== curRow.line_user_id ||
                            oldRow.verification_code !== curRow.verification_code
                        ) {
                            if (eventMatches('UPDATE')) {
                                sub.callback({ eventType: 'UPDATE', new: curRow, old: oldRow });
                            }
                        }
                    }
                    if (res.data.length < 50 && eventMatches('DELETE')) {
                        var prevKeys = Object.keys(prevMap);
                        for (var p = 0; p < prevKeys.length; p++) {
                            var pKey = prevKeys[p];
                            if (!nextMap[pKey]) {
                                sub.callback({ eventType: 'DELETE', new: {}, old: prevMap[pKey] });
                            }
                        }
                    }
                }
                sub.snapshot = nextMap;
            }

            var ch = {
                name: name,
                on: function (type, filterCfg, callback) {
                    if (type === 'postgres_changes' && filterCfg && filterCfg.table && typeof callback === 'function') {
                        subs.push({
                            table: filterCfg.table,
                            event: filterCfg.event || '*',
                            callback: callback,
                            snapshot: null
                        });
                    }
                    return ch;
                },
                subscribe: function () {
                    active = true;
                    if (timerId) clearInterval(timerId);
                    for (var i = 0; i < subs.length; i++) {
                        pollTable(subs[i]);
                    }
                    timerId = setInterval(function () {
                        for (var j = 0; j < subs.length; j++) {
                            pollTable(subs[j]);
                        }
                    }, 2000);
                    return ch;
                },
                unsubscribe: function () {
                    active = false;
                    if (timerId) {
                        clearInterval(timerId);
                        timerId = null;
                    }
                }
            };

            channels.push(ch);
            return ch;
        }

        function removeChannel(ch) {
            if (ch && typeof ch.unsubscribe === 'function') {
                ch.unsubscribe();
            }
            channels = channels.filter(function (c) { return c !== ch; });
        }

        return {
            workerUrl: baseUrl,
            auth: auth,
            from: createQueryBuilder,
            functions: functions,
            channel: channel,
            removeChannel: removeChannel
        };
    }

    global.CloudflareClient = {
        createClient: createClient
    };
})(typeof window !== 'undefined' ? window : globalThis);
