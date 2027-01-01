"""Netatmo Pro: webhooks added on top of the normal 10-minute polling.

Readings carried by a message are written to the devices at once; the next poll replaces
them as usual. Values are used only when the message carries Netatmo's signature made with
this app's client secret; otherwise the station is read instead. Every message is saved in
persist/webhook_messages.log.
"""

import hashlib
import hmac
import json
import os
import threading
import time
import uuid as _uuid

import requests
import udi_interface

import netatmo_nodes as nn

LOGGER = udi_interface.LOGGER

HOOKS = 'https://api.netatmo.com/webhooks/v1/'
PORTAL = 'https://my.isy.io/api/eisy/pg3/webhook/noresponse/%s/%s'
MIN_GAP = 300        # at most one extra read per 5 minutes, however many messages arrive

OFF, ON, FAILED = 0, 1, 2

BOX = [{'name': 'use_webhooks', 'title': 'Use webhooks', 'type': 'BOOLEAN', 'defaultValue': True,
        'desc': 'The plugin always reads your station about every 10 minutes. Checked, Netatmo can also '
                'tell the plugin to read sooner when something happens. Webhooks need PG3 Remote Access '
                'turned on for your eisy at my.isy.io.'}]

_s = {'want': None, 'state': OFF, 'count': 0, 'last_read': 0.0, 'timer': None,
      'token': None, 'subscribed': False, 'typed': {}}
_probe = threading.Event()
_read_lock = threading.Lock()
_switch_lock = threading.Lock()


def read(ctrl, add_nodes=False):
    """Every station read goes through here so two never run at once."""
    with _read_lock:
        _s['last_read'] = time.time()
        return nn.poll(ctrl, add_nodes=add_nodes)


def _show(ctrl):
    try:
        ctrl.setDriver('GV0', _s['state'], True, True)
        ctrl.setDriver('GV1', _s['count'], True, True)
    except Exception as ex:
        LOGGER.error('connection values not set: %s', ex)


def _url(poly):
    uid = getattr(poly, 'uuid', None)
    slot = getattr(poly, 'profileNum', None)
    if not uid or slot is None:
        try:
            cfg = poly.getConfig()
            uid = uid or cfg.get('uuid')
            slot = slot if slot is not None else cfg.get('profileNum')
        except Exception:
            pass
    if not uid or slot is None:
        return None
    return PORTAL % (uid, slot)


def _flag_path(ctrl):
    return os.path.join(ctrl.persist_dir, 'webhook_registered')


def _access_token():
    with nn._c['lock']:
        tok = nn._c['tok']
        if not tok.get('access') or time.time() > tok.get('expires', 0) - 120:
            if not nn._c_refresh():
                return None
        return nn._c['tok'].get('access')


def _call(method, url=HOOKS, **kwargs):
    """Returns (http status, parsed answer or None)."""
    token = _access_token()
    if not token:
        return None, None
    try:
        r = requests.request(method, url, headers={'Authorization': 'Bearer ' + token},
                             timeout=20, **kwargs)
    except Exception as ex:
        LOGGER.warning('webhook %s could not reach Netatmo: %s', method, ex)
        return None, None
    try:
        answer = r.json()
    except Exception:
        answer = None
    return r.status_code, answer


def _good(status, answer):
    return status in (200, 201, 204) and not (isinstance(answer, dict) and answer.get('error'))


def _register(url):
    status, answer = _call('GET')
    current = []
    if _good(status, answer) and isinstance(answer, dict) and isinstance(answer.get('body'), list):
        current = [w.get('url') for w in answer['body'] if isinstance(w, dict) and w.get('url')]
    if url in current:
        return True
    method = 'PUT' if current else 'POST'
    status, answer = _call(method, json={'url': url})
    if status == 409:
        status, answer = _call('PUT', json={'url': url})
    if _good(status, answer):
        return True
    LOGGER.warning('webhook registration answered %s; trying the older address', status)
    status, answer = _call('POST', nn.API + '/api/addwebhook', params={'url': url})
    if _good(status, answer):
        return True
    LOGGER.warning('webhook registration failed (%s)', status)
    return False


TEST_RESULT = 'GV4'
LAST_MESSAGE = 'GV3'
KEEP = 1000000      # bytes kept in the message file before it is rotated

# name in a message (lower case) -> name in a station reading
MEASURE = {'windspeed': 'WindStrength', 'gustspeed': 'GustStrength', 'noise_current': 'Noise',
           'pressure_sea': 'Pressure', 'pressure_abs': 'AbsolutePressure',
           'temperature': 'Temperature', 'co2': 'CO2', 'humidity': 'Humidity', 'noise': 'Noise',
           'pressure': 'Pressure', 'absolutepressure': 'AbsolutePressure',
           'absolute_pressure': 'AbsolutePressure', 'rain': 'Rain', 'sum_rain_1': 'sum_rain_1',
           'sum_rain_24': 'sum_rain_24', 'wind_strength': 'WindStrength', 'windstrength': 'WindStrength',
           'wind_angle': 'WindAngle', 'windangle': 'WindAngle', 'gust_strength': 'GustStrength',
           'guststrength': 'GustStrength', 'wind_gust': 'GustStrength', 'gust_angle': 'GustAngle',
           'gustangle': 'GustAngle', 'wind_gust_angle': 'GustAngle', 'min_temp': 'min_temp',
           'max_temp': 'max_temp', 'max_wind_str': 'max_wind_str', 'max_wind_angle': 'max_wind_angle'}
STATUS = {'rf_status': 'rf_status', 'rf_strength': 'rf_status', 'wifi_status': 'wifi_status',
          'wifi_strength': 'wifi_status', 'battery_vp': 'battery_vp', 'battery_level': 'battery_vp'}


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _signature(data, body_text):
    """'ok', 'failed' or 'none'."""
    headers = data.get('headers') if isinstance(data, dict) else None
    given = next((str(v) for k, v in (headers or {}).items() if k.lower() == 'x-netatmo-secret'), None)
    secret = nn._c.get('secret')
    if not given or not secret:
        return 'none'
    texts = [body_text]
    try:
        obj = json.loads(body_text)
        texts += [json.dumps(obj, separators=(',', ':')),
                  json.dumps(obj, separators=(',', ':'), ensure_ascii=False)]
    except Exception:
        pass
    for text in texts:
        want = hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(want, given.strip().lower()):
            return 'ok'
    return 'failed'


def _keep(ctrl, body_text, signature):
    LOGGER.warning('webhook message received (signature %s): %s', signature, body_text[:1500])
    path = os.path.join(ctrl.persist_dir, 'webhook_messages.log')
    try:
        if os.path.exists(path) and os.path.getsize(path) > KEEP:
            os.replace(path, path + '.1')
        with open(path, 'a') as f:
            f.write(json.dumps({'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'signature': signature,
                                'body': body_text}) + '\n')
        os.chmod(path, 0o666)
    except Exception as ex:
        LOGGER.error('message not saved: %s', ex)


def _modules(body):
    """The device entries in a message, wherever Netatmo puts them."""
    found = []
    boxes = [body, body.get('extra_params'), body.get('data')]
    if isinstance(body.get('data'), dict):
        boxes.append(body['data'].get('extra_params'))
    home = body.get('home')
    boxes.append(home)
    for box in boxes:
        if isinstance(box, dict) and isinstance(box.get('modules'), list):
            found += [m for m in box['modules'] if isinstance(m, dict)]
    if not found:
        extra = body.get('extra_params') if isinstance(body.get('extra_params'), dict) else {}
        one = dict(body, **extra)
        ident = one.get('module_id') or one.get('device_id') or one.get('id')
        if ident:
            found = [dict(one, id=ident)]
    return found


def _reading(module, stamp):
    """One message entry in the shape of a station reading, or None if it holds no values."""
    d, dash = {'partial': True}, {}
    values = dict(module)
    if isinstance(module.get('dashboard_data'), dict):
        values.update(module['dashboard_data'])
    for key, value in values.items():
        low = str(key).lower()
        if low in MEASURE and _number(value):
            dash[MEASURE[low]] = value
        elif low in ('temp_trend', 'trend_temperature'):
            dash['temp_trend'] = str(value)
        elif low in STATUS and _number(value):
            d[STATUS[low]] = value
    if 'Noise' not in dash and _number(values.get('noise_avg')):
        dash['Noise'] = values['noise_avg']
    if 'reachable' in values:
        d['reachable'] = bool(values['reachable'])
    if not dash and len(d) == 1:
        return None
    if dash:
        when = values.get('time_utc') or values.get('timestamp') or values.get('last_seen') or stamp
        dash['time_utc'] = when if _number(when) else time.time()
    d['dashboard_data'] = dash
    return d


def _apply(ctrl, body):
    """Write the readings in a message to the devices. Returns how many devices changed."""
    stamp = body.get('time_stamp') or body.get('ts') or body.get('time_server')
    changed = 0
    for module in _modules(body):
        ident = module.get('id') or module.get('_id') or module.get('module_id')
        node = ctrl.poly.getNode(nn._addr(ident)) if ident else None
        reading = _reading(module, stamp) if node is not None and hasattr(node, 'apply') else None
        if reading is None:
            continue
        try:
            node.apply(reading)
            changed += 1
            LOGGER.warning('webhook values written to %s: %s', node.name,
                           sorted(reading['dashboard_data']) or 'status only')
        except Exception as ex:
            LOGGER.error('webhook values for %s not written: %s', ident, ex)
    return changed


def _result(ctrl, value):
    try:
        ctrl.setDriver(TEST_RESULT, value, True, True)
    except Exception as ex:
        LOGGER.error('test result not shown: %s', ex)


def test(ctrl):
    """The Test Webhook button."""
    def run():
        with _switch_lock:
            url = _url(ctrl.poly)
            if not _s['want'] or not url:
                _result(ctrl, 3)
                return
            _result(ctrl, 1)
            ok = _s['state'] == ON and _portal_test(url) and _register(url)
            if not ok:
                _s['state'] = OFF
                _start(ctrl)
                ok = _s['state'] == ON
            _result(ctrl, 2 if ok else 4)
    _later(run)


def _portal_test(url):
    """Send ourselves one message through the UD portal."""
    _s['token'] = _uuid.uuid4().hex
    _probe.clear()
    try:
        r = requests.post(url, json={'event': 'webhook-test', 'token': _s['token']}, timeout=15)
        if r.status_code != 200:
            LOGGER.warning('UD portal answered %s to the webhook test', r.status_code)
            return False
    except Exception as ex:
        LOGGER.warning('UD portal not reachable for the webhook test: %s', ex)
        return False
    return _probe.wait(20)


def _start(ctrl):
    if not nn._c_ready():
        # not signed in yet: the sign-in message says what to do, this is not a webhook fault
        _s['state'] = FAILED
        _show(ctrl)
        return
    poly = ctrl.poly
    url = _url(poly)
    ok = False
    if url and nn._c_ready():
        try:
            poly._enableWebhook = True
            poly.webhookStart({'name': 'NetatmoWeather'})
            time.sleep(3)
            if _portal_test(url):
                ok = _register(url)
        except Exception as ex:
            LOGGER.error('webhook start failed: %s', ex)
    _s['state'] = ON if ok else FAILED
    _result(ctrl, 2 if ok else 4)
    if ok:
        try:
            open(_flag_path(ctrl), 'w').write(url)
        except Exception as ex:
            LOGGER.error('webhook flag not saved: %s', ex)
        nn._notice(ctrl, 'netatmo_webhook', '')
        LOGGER.warning('webhooks are on')
    else:
        nn._notice(ctrl, 'netatmo_webhook',
                   'Netatmo: webhooks are not working, so only the 10-minute polling is in use. '
                   'Turn on PG3 Remote Access for this eisy at my.isy.io; the plugin tries again every hour.')
    _show(ctrl)


def _stop(ctrl):
    if os.path.exists(_flag_path(ctrl)):
        status, answer = _call('DELETE')
        if _good(status, answer):
            os.remove(_flag_path(ctrl))
        else:
            LOGGER.warning('old webhook not removed (%s), will retry', status)
    _s['state'] = OFF
    nn._notice(ctrl, 'netatmo_webhook', '')
    _show(ctrl)


def _switch(ctrl):
    with _switch_lock:
        if not _s['want']:
            _stop(ctrl)
        elif _s['state'] != ON:
            _start(ctrl)


def _later(fn, *args):
    t = threading.Thread(target=fn, args=args, daemon=True)
    t.start()
    return t


def _custom(ctrl, key, data):
    udi_interface.Custom(ctrl.poly, key).load(data, True)


def _choose(ctrl, want, save):
    """The one place the connection choice changes. save=True also updates the checkbox."""
    if save:
        _s['typed'] = dict(_s['typed'], use_webhooks=want)
        try:
            _custom(ctrl, 'customtypeddata', _s['typed'])
        except Exception as ex:
            LOGGER.error('checkbox not saved: %s', ex)
    if want == _s['want']:
        return
    _s['want'] = want
    if _s['subscribed']:
        _later(_switch, ctrl)


def setting(ctrl, params):
    """Configuration values. Only removes the fill-in CONNECTION line an earlier build added."""
    if not params or 'refresh_token' not in params or 'CONNECTION' not in params:
        return
    saved = dict(params)
    old = str(saved.pop('CONNECTION')).strip().lower()
    try:
        _custom(ctrl, 'customparams', saved)
    except Exception as ex:
        LOGGER.warning('CONNECTION line not removed: %s', ex)
    if old.startswith('webhook'):
        _choose(ctrl, True, True)


def checkbox(ctrl, data):
    if not isinstance(data, dict):
        return
    _s['typed'] = dict(data)
    if 'use_webhooks' in data:
        _choose(ctrl, str(data['use_webhooks']).strip().lower() in ('true', '1'), False)


def start(ctrl):
    if not _s['subscribed']:
        ctrl.poly.subscribe(ctrl.poly.WEBHOOK, lambda data=None: received(ctrl, data))
        try:
            _custom(ctrl, 'customtypedparams', BOX)
        except Exception as ex:
            LOGGER.error('checkbox not created: %s', ex)
        _s['subscribed'] = True
        ctrl.poly.subscribe(ctrl.poly.CUSTOMTYPEDDATA, lambda data=None: checkbox(ctrl, data))
    if _s['want'] is None:
        _choose(ctrl, True, False)
    _show(ctrl)
    _later(_switch, ctrl)


def resigned(ctrl):
    """A new sign-in: register the webhook again, now, with the app just used."""
    if _s['want']:
        _s['state'] = FAILED
        _later(_switch, ctrl)


def hourly(ctrl):
    """Long poll: retry a failed setup, or check Netatmo still has our address."""
    if _s['want'] and _s['state'] == FAILED:
        _later(_switch, ctrl)
    elif _s['want'] and _s['state'] == ON:
        url = _url(ctrl.poly)
        if url and not _register(url):
            _s['state'] = FAILED
            _show(ctrl)
    elif not _s['want'] and os.path.exists(_flag_path(ctrl)):
        _later(_switch, ctrl)


def _event_read(ctrl):
    _s['timer'] = None
    read(ctrl)


def received(ctrl, data):
    raw = data.get('body') if isinstance(data, dict) and 'body' in data else data
    body = raw
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except Exception:
            body = None
    text = raw if isinstance(raw, str) else json.dumps(raw)
    if not isinstance(body, dict):
        _keep(ctrl, text, 'none')
        LOGGER.warning('webhook message not understood, ignored')
        return
    if body.get('event') == 'webhook-test':
        if body.get('token') == _s['token']:
            _probe.set()
        return
    signature = _signature(data, text)
    _keep(ctrl, text, signature)
    try:
        ctrl.setDriver(LAST_MESSAGE, int(time.time()), True, True, 151)
    except Exception as ex:
        LOGGER.error('message time not shown: %s', ex)
    kind = body.get('push_type') or body.get('event_type')
    if kind in ('webhook_activation', 'webhook_deletion'):
        LOGGER.warning('Netatmo: %s', kind)
        return
    if _s['state'] != ON:
        return
    _s['count'] += 1
    _show(ctrl)
    if signature == 'ok' and _apply(ctrl, body):
        return
    # nothing usable in the message: read the station instead
    if _s['timer'] is None:
        wait = max(0.0, _s['last_read'] + MIN_GAP - time.time())
        _s['timer'] = threading.Timer(wait, _event_read, args=(ctrl,))
        _s['timer'].daemon = True
        _s['timer'].start()
