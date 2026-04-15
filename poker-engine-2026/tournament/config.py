BOTS = [
    {"name": "TAG", "class_path": "bots.bot_tag.TAGBot", "port": 9000},
    {"name": "LAG", "class_path": "bots.bot_lag.LAGBot", "port": 9001},
    {"name": "CallingStation", "class_path": "bots.bot_calling_station.CallingStationBot", "port": 9002},
    {"name": "Adaptive", "class_path": "bots.bot_adaptive.AdaptiveBot", "port": 9003},
    {"name": "GTO", "class_path": "bots.bot_gto.GTOBot", "port": 9004},
    {"name": "Trapper", "class_path": "bots.bot_trapper.TrapperBot", "port": 9005},
]

MATCHES_PER_PAIR = 10
HANDS_PER_MATCH = 1000
BASE_ELO = 1500
ELO_K = 32
RESULTS_DIR = "results"
