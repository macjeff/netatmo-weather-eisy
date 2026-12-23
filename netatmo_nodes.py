"""Netatmo weather station: cloud client (api.netatmo.com only) and the node classes."""

import json
import os
import threading
import time

import requests
import udi_interface

LOGGER = udi_interface.LOGGER

API = 'https://api.netatmo.com'
TOKEN_URL = API + '/oauth2/token'
DATA_URL = API + '/api/getstationsdata'
UNKNOWN = 99
SCHEMA = '2'

# battery_vp thresholds (millivolts) per module type: maximum, full, high, medium, low
BATT = {
    'NAModule1': (6000, 5500, 5000, 4500, 4000),
    'NAModule2': (6000, 5590, 5180, 4770, 4360),
    'NAModule3': (6000, 5500, 5000, 4500, 4000),
    'NAModule4': (6000, 5640, 5280, 4920, 4560),
}

_state = {'unit': 'F', 'hook': None, 'params': {}, 'wd_limit': 3600, 'wd_last': 0.0, 'wd_on': False}


def _fahrenheit():
    return _state['unit'] == 'F'


def _addr(mac):
    return str(mac).replace(':', '').lower()[:14]


def _set(node, drv, val, uom=None):
    if val is None:
        return
    try:
        if uom is None:
            node.setDriver(drv, val)
        else:
            node.setDriver(drv, val, True, False, uom)
    except Exception as ex:
        LOGGER.error('set %s on %s failed: %s', drv, getattr(node, 'address', '?'), ex)


def _temp(node, drv, c):
    if c is None:
        return
    if _fahrenheit():
        _set(node, drv, round(c * 9.0 / 5.0 + 32.0, 1), 17)
    else:
        _set(node, drv, round(c, 1), 4)


def _trend(txt):
    return {'stable': 0, 'up': 1, 'down': 2}.get(str(txt).lower(), UNKNOWN)


def _rf(v):
    # Netatmo rf status: lower number is better; 90 and up is bad
    if v is None:
        return UNKNOWN
    if v <= 60:
        return 0
    if v <= 80:
        return 1
    return 2


def _wifi(v):
    if v is None:
        return UNKNOWN
    if v <= 56:
        return 0
    if v <= 71:
        return 1
    return 2


def _battery(mtype, vp):
    th = BATT.get(mtype)
    if th is None or vp is None:
        return UNKNOWN
    for level, limit in enumerate(th):
        if vp >= limit:
            return level
    return 5


def _age(dash):
    t = (dash or {}).get('time_utc')
    if not t:
        return None
    return max(0, int((time.time() - t) / 60))


def _stamp(node, drv, d):
    t = (d.get('dashboard_data') or {}).get('time_utc')
    if t:
        _set(node, drv, int(t), 151)


def _full(d, key):
    """A webhook message may carry only some values: do not blank the others."""
    return not d.get('partial') or key in d


def _newest(node, d):
    """A poll can be older than what a webhook message already wrote: keep the newer values."""
    dash = d.get('dashboard_data') or {}
    when = dash.get('time_utc')
    if not when:
        return d
    last = getattr(node, 'last_utc', 0)
    if when > last:
        node.last_utc, node.fresh = when, set(dash)
        return d
    if when == last:
        node.fresh = node.fresh | set(dash)
        return d
    kept = {k: v for k, v in dash.items() if k not in node.fresh}
    kept['time_utc'] = last
    return dict(d, dashboard_data=kept)


def _common(node, d):
    _set(node, 'ST', 1 if d.get('reachable', True) else 0)


_c = {'cid': '', 'secret': '', 'own': ('', ''), 'shared': ('', ''), 'tok': {}, 'error': '', 'path': None, 'lock': threading.Lock()}


def _c_init(persist_dir):
    if _c['path'] is None:
        _c['path'] = os.path.join(persist_dir, 'netatmo_tokens.json')
        try:
            with open(_c['path']) as f:
                _c['tok'] = json.load(f)
        except Exception:
            _c['tok'] = {}
        _c_app()


def _c_app():
    # a sign-in made with the Authenticate button belongs to the shared app; a pasted
    # token belongs to the user's own app. A token only refreshes with its own app.
    pair = _c['shared'] if _c['tok'].get('source') == 'button' else _c['own']
    _c['cid'], _c['secret'] = pair


def shared_app(data):
    """The app set up in the store entry, handed to the plugin by PG3."""
    if isinstance(data, dict) and data.get('client_id') and data.get('client_secret'):
        with _c['lock']:
            _c['shared'] = (str(data['client_id']).strip(), str(data['client_secret']).strip())
            _c_app()


def signed_in(ctrl, token):
    """The user pressed Authenticate; PG3 already traded the code for tokens."""
    if not (token or {}).get('refresh_token'):
        LOGGER.error('Authenticate gave no refresh token')
        return
    _c_init(ctrl.persist_dir)
    with _c['lock']:
        _c['tok'] = {'seed': _c['tok'].get('seed'), 'source': 'button',
                     'refresh': token['refresh_token'], 'access': token.get('access_token', ''),
                     'expires': time.time() + int(token.get('expires_in', 10800))}
        _c_app()
        _c_save()
    LOGGER.warning('signed in with the Authenticate button')
    threading.Thread(target=poll, args=(ctrl,), daemon=True).start()


def _c_save():
    try:
        with open(_c['path'], 'w') as f:
            json.dump(_c['tok'], f)
        os.chmod(_c['path'], 0o666)
    except Exception as ex:
        LOGGER.error('token file not saved: %s', ex)


def _c_configure(cid, secret, seed):
    with _c['lock']:
        _c['own'] = ((cid or '').strip(), (secret or '').strip())
        seed = (seed or '').strip()
        if seed and seed != _c['tok'].get('seed'):
            LOGGER.warning('a new refresh_token was entered, using it')
            _c['tok'] = {'seed': seed, 'refresh': seed, 'access': '', 'expires': 0}
            _c_save()
        _c_app()


def _c_ready():
    return bool(_c['cid'] and _c['secret'] and _c['tok'].get('refresh'))


def _c_refresh():
    tok = _c['tok']
    rt = tok.get('refresh')
    if not (_c['cid'] and _c['secret'] and rt):
        _c['error'] = 'setup'
        return False
    try:
        r = requests.post(TOKEN_URL, data={
            'grant_type': 'refresh_token', 'refresh_token': rt,
            'client_id': _c['cid'], 'client_secret': _c['secret']}, timeout=20)
    except Exception as ex:
        LOGGER.error('token refresh could not reach Netatmo: %s', ex)
        _c['error'] = 'network'
        return False
    if r.status_code != 200:
        LOGGER.error('token refresh failed: %s %s', r.status_code, r.text[:200])
        _c['error'] = 'auth' if r.status_code in (400, 401, 403) else 'network'
        return False
    try:
        j = r.json()
        tok['access'] = j['access_token']
        tok['refresh'] = j.get('refresh_token', rt)
        tok['expires'] = time.time() + int(j.get('expires_in', 10800))
    except Exception as ex:
        LOGGER.error('token answer not understood: %s', ex)
        _c['error'] = 'network'
        return False
    _c_save()
    _c['error'] = ''
    return True


def _c_stations():
    with _c['lock']:
        tok = _c['tok']
        for attempt in (1, 2):
            if attempt == 2 or not tok.get('access') or time.time() > tok.get('expires', 0) - 120:
                if not _c_refresh():
                    return None
            try:
                r = requests.get(DATA_URL, params={'get_favorites': 'false'},
                                 headers={'Authorization': 'Bearer ' + tok['access']}, timeout=30)
            except Exception as ex:
                LOGGER.error('station data could not reach Netatmo: %s', ex)
                _c['error'] = 'network'
                return None
            if r.status_code in (401, 403) and attempt == 1:
                LOGGER.warning('Netatmo refused the access token (%s), refreshing once', r.status_code)
                tok['expires'] = 0
                continue
            if r.status_code != 200:
                LOGGER.error('station data failed: %s %s', r.status_code, r.text[:200])
                _c['error'] = 'auth' if r.status_code in (401, 403) else 'network'
                return None
            try:
                devices = r.json()['body']['devices']
            except Exception as ex:
                LOGGER.error('station data answer not understood: %s', ex)
                _c['error'] = 'network'
                return None
            _c['error'] = ''
            return devices
    return None


class MainUnit(udi_interface.Node):
    id = 'mainunit'
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 2},
        {'driver': 'CLITEMP', 'value': 0, 'uom': 17},
        {'driver': 'CO2LVL', 'value': 0, 'uom': 54},
        {'driver': 'CLIHUM', 'value': 0, 'uom': 22},
        {'driver': 'GV3', 'value': 0, 'uom': 12},
        {'driver': 'BARPRES', 'value': 0, 'uom': 117},
        {'driver': 'GV5', 'value': 0, 'uom': 117},
        {'driver': 'GV6', 'value': 0, 'uom': 17},
        {'driver': 'GV7', 'value': 0, 'uom': 17},
        {'driver': 'GV8', 'value': 99, 'uom': 25},
        {'driver': 'GV10', 'value': 0, 'uom': 44},
        {'driver': 'GV11', 'value': 99, 'uom': 25},
        {'driver': 'GV12', 'value': 0, 'uom': 151},
    ]

    def apply(self, d):
        d = _newest(self, d)
        _common(self, d)
        self.mtype = d.get('type') or getattr(self, 'mtype', None)
        dash = d.get('dashboard_data') or {}
        _temp(self, 'CLITEMP', dash.get('Temperature'))
        _set(self, 'CO2LVL', dash.get('CO2'))
        _set(self, 'CLIHUM', dash.get('Humidity'))
        _set(self, 'GV3', dash.get('Noise'))
        for drv, key in (('BARPRES', 'Pressure'), ('GV5', 'AbsolutePressure')):
            v = dash.get(key)
            if v is not None:
                if _fahrenheit():
                    _set(self, drv, round(v * 0.02953, 2), 23)
                else:
                    _set(self, drv, round(v, 1), 117)
        _temp(self, 'GV6', dash.get('min_temp'))
        _temp(self, 'GV7', dash.get('max_temp'))
        if dash and (not d.get('partial') or 'temp_trend' in dash):
            _set(self, 'GV8', _trend(dash.get('temp_trend', '')))
        _set(self, 'GV10', _age(dash))
        if _full(d, 'wifi_status'):
            _set(self, 'GV11', _wifi(d.get('wifi_status')))
        _stamp(self, 'GV12', d)

    def force(self, *args, **kwargs):
        if _state['hook']:
            _state['hook']()

    commands = {'UPDATE': force, 'QUERY': force}


class Indoor(udi_interface.Node):
    id = 'indoor'
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 2},
        {'driver': 'CLITEMP', 'value': 0, 'uom': 17},
        {'driver': 'CO2LVL', 'value': 0, 'uom': 54},
        {'driver': 'CLIHUM', 'value': 0, 'uom': 22},
        {'driver': 'GV3', 'value': 0, 'uom': 17},
        {'driver': 'GV4', 'value': 0, 'uom': 17},
        {'driver': 'GV5', 'value': 99, 'uom': 25},
        {'driver': 'GV6', 'value': 0, 'uom': 44},
        {'driver': 'GV7', 'value': 99, 'uom': 25},
        {'driver': 'GV8', 'value': 99, 'uom': 25},
        {'driver': 'GV9', 'value': 0, 'uom': 151},
    ]

    def apply(self, d):
        d = _newest(self, d)
        _common(self, d)
        self.mtype = d.get('type') or getattr(self, 'mtype', None)
        dash = d.get('dashboard_data') or {}
        _temp(self, 'CLITEMP', dash.get('Temperature'))
        _set(self, 'CO2LVL', dash.get('CO2'))
        _set(self, 'CLIHUM', dash.get('Humidity'))
        _temp(self, 'GV3', dash.get('min_temp'))
        _temp(self, 'GV4', dash.get('max_temp'))
        if dash and (not d.get('partial') or 'temp_trend' in dash):
            _set(self, 'GV5', _trend(dash.get('temp_trend', '')))
        _set(self, 'GV6', _age(dash))
        if _full(d, 'battery_vp'):
            _set(self, 'GV7', _battery(self.mtype, d.get('battery_vp')))
        if _full(d, 'rf_status'):
            _set(self, 'GV8', _rf(d.get('rf_status')))
        _stamp(self, 'GV9', d)

    def force(self, *args, **kwargs):
        if _state['hook']:
            _state['hook']()

    commands = {'UPDATE': force, 'QUERY': force}


class Outdoor(udi_interface.Node):
    id = 'outdoor'
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 2},
        {'driver': 'CLITEMP', 'value': 0, 'uom': 17},
        {'driver': 'CLIHUM', 'value': 0, 'uom': 22},
        {'driver': 'GV2', 'value': 0, 'uom': 17},
        {'driver': 'GV3', 'value': 0, 'uom': 17},
        {'driver': 'GV4', 'value': 99, 'uom': 25},
        {'driver': 'GV5', 'value': 0, 'uom': 44},
        {'driver': 'GV6', 'value': 99, 'uom': 25},
        {'driver': 'GV7', 'value': 99, 'uom': 25},
        {'driver': 'GV8', 'value': 0, 'uom': 151},
    ]

    def apply(self, d):
        d = _newest(self, d)
        _common(self, d)
        self.mtype = d.get('type') or getattr(self, 'mtype', None)
        dash = d.get('dashboard_data') or {}
        _temp(self, 'CLITEMP', dash.get('Temperature'))
        _set(self, 'CLIHUM', dash.get('Humidity'))
        _temp(self, 'GV2', dash.get('min_temp'))
        _temp(self, 'GV3', dash.get('max_temp'))
        if dash and (not d.get('partial') or 'temp_trend' in dash):
            _set(self, 'GV4', _trend(dash.get('temp_trend', '')))
        _set(self, 'GV5', _age(dash))
        if _full(d, 'battery_vp'):
            _set(self, 'GV6', _battery(self.mtype, d.get('battery_vp')))
        if _full(d, 'rf_status'):
            _set(self, 'GV7', _rf(d.get('rf_status')))
        _stamp(self, 'GV8', d)

    def force(self, *args, **kwargs):
        if _state['hook']:
            _state['hook']()

    commands = {'UPDATE': force, 'QUERY': force}


class Rain(udi_interface.Node):
    id = 'rain'
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 2},
        {'driver': 'GV0', 'value': 0, 'uom': 105},
        {'driver': 'GV1', 'value': 0, 'uom': 105},
        {'driver': 'GV2', 'value': 0, 'uom': 105},
        {'driver': 'GV3', 'value': 0, 'uom': 44},
        {'driver': 'GV4', 'value': 99, 'uom': 25},
        {'driver': 'GV5', 'value': 99, 'uom': 25},
        {'driver': 'GV6', 'value': 0, 'uom': 151},
    ]

    def _amt(self, drv, mm):
        if mm is None:
            return
        if _fahrenheit():
            _set(self, drv, round(mm / 25.4, 2), 105)
        else:
            _set(self, drv, round(mm, 1), 82)

    def apply(self, d):
        d = _newest(self, d)
        _common(self, d)
        self.mtype = d.get('type') or getattr(self, 'mtype', None)
        dash = d.get('dashboard_data') or {}
        self._amt('GV0', dash.get('Rain'))
        self._amt('GV1', dash.get('sum_rain_1'))
        self._amt('GV2', dash.get('sum_rain_24'))
        _set(self, 'GV3', _age(dash))
        if _full(d, 'battery_vp'):
            _set(self, 'GV4', _battery(self.mtype, d.get('battery_vp')))
        if _full(d, 'rf_status'):
            _set(self, 'GV5', _rf(d.get('rf_status')))
        _stamp(self, 'GV6', d)

    def force(self, *args, **kwargs):
        if _state['hook']:
            _state['hook']()

    commands = {'UPDATE': force, 'QUERY': force}


class Wind(udi_interface.Node):
    id = 'wind'
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 2},
        {'driver': 'GV0', 'value': 0, 'uom': 48},
        {'driver': 'GV1', 'value': 0, 'uom': 14},
        {'driver': 'GV2', 'value': 0, 'uom': 48},
        {'driver': 'GV3', 'value': 0, 'uom': 14},
        {'driver': 'GV4', 'value': 0, 'uom': 48},
        {'driver': 'GV5', 'value': 0, 'uom': 14},
        {'driver': 'GV6', 'value': 0, 'uom': 44},
        {'driver': 'GV7', 'value': 99, 'uom': 25},
        {'driver': 'GV8', 'value': 99, 'uom': 25},
        {'driver': 'GV9', 'value': 0, 'uom': 151},
    ]

    def _speed(self, drv, kmh):
        if kmh is None:
            return
        if _fahrenheit():
            _set(self, drv, round(kmh * 0.621371, 1), 48)
        else:
            _set(self, drv, round(kmh, 1), 32)

    def apply(self, d):
        d = _newest(self, d)
        _common(self, d)
        self.mtype = d.get('type') or getattr(self, 'mtype', None)
        dash = d.get('dashboard_data') or {}
        self._speed('GV0', dash.get('WindStrength'))
        _set(self, 'GV1', dash.get('WindAngle'))
        self._speed('GV2', dash.get('GustStrength'))
        _set(self, 'GV3', dash.get('GustAngle'))
        self._speed('GV4', dash.get('max_wind_str'))
        _set(self, 'GV5', dash.get('max_wind_angle'))
        _set(self, 'GV6', _age(dash))
        if _full(d, 'battery_vp'):
            _set(self, 'GV7', _battery(self.mtype, d.get('battery_vp')))
        if _full(d, 'rf_status'):
            _set(self, 'GV8', _rf(d.get('rf_status')))
        _stamp(self, 'GV9', d)

    def force(self, *args, **kwargs):
        if _state['hook']:
            _state['hook']()

    commands = {'UPDATE': force, 'QUERY': force}


def _keep_new_values(self, saved):
    """eisy hands back the values it has saved; keep the ones this version added or renamed."""
    old = {d['driver']: d for d in saved}
    self.drivers = [dict(d) for d in type(self).drivers]
    for d in self.drivers:
        if d['driver'] in old:
            d['value'] = old[d['driver']]['value']
            d['uom'] = old[d['driver']]['uom']


for _cls in (MainUnit, Indoor, Outdoor, Rain, Wind):
    _cls.updateDrivers = _keep_new_values


MODULE_CLASSES = {'NAModule1': Outdoor, 'NAModule2': Wind, 'NAModule3': Rain, 'NAModule4': Indoor}


# one configuration line per weather station: 1 = include it, 0 = leave it out
STATION = 'Station '


def _station_key(dev, used):
    name = str(dev.get('station_name') or dev.get('home_name') or dev.get('module_name') or '').strip()
    key = STATION + (name or _addr(dev.get('_id')))
    if key in used:
        key = key + ' ' + _addr(dev.get('_id'))[-4:]
    used.add(key)
    return key


def _enabled(value):
    return str(value).strip().lower() not in ('0', 'no', 'off', 'false')


def _chosen(ctrl, devices):
    """The stations to show. A new station gets its own line in the configuration, switched on."""
    used, keep, missing = set(), [], []
    for dev in devices:
        key = _station_key(dev, used)
        value = _state['params'].get(key)
        if value is None:
            missing.append(key)
            keep.append(dev)
        elif _enabled(value):
            keep.append(dev)
        else:
            _remove(ctrl, dev)
    # never write before the configuration has arrived: it would replace the sign-in lines
    if missing and _state['params']:
        saved = dict(_state['params'])
        saved.update({key: '1' for key in missing})
        _state['params'] = saved
        try:
            udi_interface.Custom(ctrl.poly, 'customparams').load(saved, True)
        except Exception as ex:
            LOGGER.warning('station setting not added to the configuration: %s', ex)
    return keep


def _remove(ctrl, dev):
    for item in [dev] + list(dev.get('modules') or []):
        addr = _addr(item.get('_id'))
        if ctrl.poly.getNode(addr) is not None:
            LOGGER.warning('station switched off, removing %s', addr)
            try:
                ctrl.poly.delNode(addr)
            except Exception as ex:
                LOGGER.error('%s not removed: %s', addr, ex)


def _may_restart(path):
    """No more than three self-restarts an hour."""
    now = time.time()
    try:
        with open(path) as f:
            past = [t for t in json.load(f) if now - t < 3600]
    except Exception:
        past = []
    if len(past) >= 3:
        return False
    try:
        with open(path, 'w') as f:
            json.dump(past + [now], f)
    except Exception:
        return False
    return True


def _watchdog(ctrl):
    """Restart the plugin if the scheduled reads stop arriving."""
    if _state['wd_on']:
        return

    def run():
        while True:
            time.sleep(60)
            limit = _state['wd_limit']
            if limit and time.time() - _state['wd_last'] > limit:
                if _may_restart(os.path.join(ctrl.persist_dir, 'watchdog.json')):
                    LOGGER.warning('no station read for %s seconds, restarting the plugin', limit)
                    ctrl.poly.restart()
                _state['wd_last'] = time.time()

    _state['wd_on'] = True
    threading.Thread(target=run, daemon=True).start()


def configure(ctrl, params):
    params = params or {}
    _state['params'] = dict(params)
    try:
        _state['wd_limit'] = max(0, int(params.get('WATCHDOG_TIMEOUT', 3600)))
    except (TypeError, ValueError):
        _state['wd_limit'] = 3600
    unit = str(params.get('TEMP_UNIT', 'F')).strip().upper()
    _state['unit'] = 'C' if unit.startswith('C') else 'F'
    _c_init(ctrl.persist_dir)
    _c_configure(params.get('clientID') or params.get('ClientID'),
                 params.get('clientSecret') or params.get('ClientSecret'), params.get('refresh_token'))
    _state['hook'] = lambda: threading.Thread(target=poll, args=(ctrl,), daemon=True).start()


def _notice(ctrl, key, text):
    try:
        if text:
            ctrl.poly.Notices[key] = text
        else:
            ctrl.poly.Notices.delete(key)
    except Exception as ex:
        LOGGER.error('notice failed: %s', ex)


def poll(ctrl, add_nodes=True):
    _state['wd_last'] = time.time()
    _c_init(ctrl.persist_dir)
    _watchdog(ctrl)
    if not _c_ready():
        ctrl.setDriver('ST', 0)
        _notice(ctrl, 'netatmo_setup', 'Netatmo: press Authenticate above and sign in to Netatmo. (To use your own Netatmo app instead, open the Configuration tab.)' if _c['shared'][0] else
                'Netatmo: enter clientID, clientSecret and refresh_token in the plugin configuration (see the configuration help), then restart.')
        return False
    _notice(ctrl, 'netatmo_setup', '')
    devices = _c_stations()
    if devices is None:
        ctrl.setDriver('ST', 0)
        if _c['error'] == 'auth' and _c['tok'].get('source') == 'button':
            _notice(ctrl, 'netatmo_problem', 'Netatmo: sign-in was refused. Press Authenticate and sign in again.')
        elif _c['error'] == 'auth':
            _notice(ctrl, 'netatmo_problem', 'Netatmo: sign-in was refused. Make a new token at dev.netatmo.com (your app, Token generator, scope read_station) and paste its refresh token into refresh_token, then restart.')
        else:
            _notice(ctrl, 'netatmo_problem', 'Netatmo: could not read the station, will retry at the next poll.')
        return False
    _notice(ctrl, 'netatmo_problem', '')
    ctrl.setDriver('ST', 1)
    _poll_ok(ctrl)
    _set(ctrl, 'GV5', int(time.time()), 151)
    for dev in _chosen(ctrl, devices):
        main_addr = _addr(dev.get('_id'))
        main = ctrl.poly.getNode(main_addr)
        if main is None:
            name = dev.get('station_name') or dev.get('module_name') or main_addr
            main = ctrl.poly.addNode(MainUnit(ctrl.poly, ctrl.address, main_addr, name))
            time.sleep(3)
        if main is not None:
            main.apply(dev)
        for mod in dev.get('modules') or []:
            cls = MODULE_CLASSES.get(mod.get('type'))
            if cls is None:
                LOGGER.warning('unknown Netatmo module type %s, skipped', mod.get('type'))
                continue
            addr = _addr(mod.get('_id'))
            node = ctrl.poly.getNode(addr)
            if node is None:
                # parent is the controller (eisy would not attach children under the main unit)
                node = ctrl.poly.addNode(cls(ctrl.poly, ctrl.address, addr, mod.get('module_name') or addr))
            if node is not None:
                node.apply(mod)
    return True


def _poll_ok(ctrl):
    # 0.x: records the time of the last successful poll so Plugin Watch can tell 'quiet because nothing changed' from 'not working'
    try:
        import os as _os, time as _t
        open(_os.path.join(ctrl.persist_dir, 'last_poll_ok'), 'w').write(str(int(_t.time())))
    except Exception:
        pass
