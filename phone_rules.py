"""Which node values send a phone or Alexa alert."""
TITLE = 'NetatmoWeather'
QUIET = ()
# (nodedef, driver, label, bad values or 'count' or 'new', words, good values)
RULES = [
    ('mainunit', 'ST', 'station', {0}, {0: 'is offline', 1: 'online'}, (1,)),
    ('indoor', 'ST', 'station', {0}, {0: 'is offline', 1: 'online'}, (1,)),
    ('indoor', 'GV7', 'battery', {4, 5}, {4: 'is low', 5: 'is very low', 0: 'full', 1: 'full', 2: 'high', 3: 'medium'}, (0, 1, 2, 3)),
    ('outdoor', 'ST', 'station', {0}, {0: 'is offline', 1: 'online'}, (1,)),
    ('outdoor', 'GV6', 'battery', {4, 5}, {4: 'is low', 5: 'is very low', 0: 'full', 1: 'full', 2: 'high', 3: 'medium'}, (0, 1, 2, 3)),
    ('wind', 'ST', 'station', {0}, {0: 'is offline', 1: 'online'}, (1,)),
    ('wind', 'GV7', 'battery', {4, 5}, {4: 'is low', 5: 'is very low', 0: 'full', 1: 'full', 2: 'high', 3: 'medium'}, (0, 1, 2, 3)),
    ('rain', 'ST', 'station', {0}, {0: 'is offline', 1: 'online'}, (1,)),
    ('rain', 'GV4', 'battery', {4, 5}, {4: 'is low', 5: 'is very low', 0: 'full', 1: 'full', 2: 'high', 3: 'medium'}, (0, 1, 2, 3)),
    ('controller', 'GV0', 'webhooks', {2}, {2: 'are not working, polling instead', 1: 'working'}, (0, 1)),
]
