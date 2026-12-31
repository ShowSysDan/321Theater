# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
PostgreSQL schema creation, migration and seeding for 3·2·1→Theater.

The app is PostgreSQL-only (3.0.0+). Connection settings come from the app's
.env (PG_* keys, see .env.example), falling back per key to the legacy
db_config.ini (db_adapter.read_db_settings).

Usage:
  python init_db.py           — create schemas + tables (idempotent), apply
                                column migrations, and seed a FRESH install
                                (defaults are only written into empty tables;
                                the admin/admin123 account only when there are
                                no users at all)
  python init_db.py --migrate — schema + column migrations only, no seeding
                                (this also runs automatically on app startup)
  python init_db.py --reset   — DROP both schemas and ALL their data (asks
                                for confirmation), then re-run init
"""
import json
import re
import sys

import app_config
import db_adapter

SEED_CONTACTS = [
    # Production
    ('Allie Shidel',          'Production Manager',         'Production',     '239-898-4419', ''),
    ('Alyssa Marinello',      'Production Manager',         'Production',     '860-707-0224', ''),
    ('Ashley Kreischer',      'Production Manager',         'Production',     '832-527-1507', ''),
    ('Cheyenne Young',        'Production Manager',         'Production',     '407-953-9686', ''),
    ('Jeff Sturgis',          'Production Manager',         'Production',     '801-971-2240', ''),
    ('John Gallagher',        'Production Manager',         'Production',     '732-770-1406', ''),
    ('Noah Mencia',           'Production Manager',         'Production',     '407-269-0286', ''),
    ('Troy Mitchell',         'Production Manager',         'Production',     '716-622-7675', ''),
    ('Don Teer',              'Director, Production',       'Production',     '407-376-4149', ''),
    ('Dw Phineas Perkins',    'Director, Production',       'Production',     '407-421-4331', ''),
    ('Kevin Griffin',         'Technical Director',         'Production',     '407-921-4584', ''),
    ('Rich Neu',              'Assoc Technical Director',   'Production',     '407-803-5153', ''),
    # Programming
    ('Andrew Birgensmith',    'Sr. Director, Programming',          'Programming',    '816-935-9120', ''),
    ('Chris Belt',            "Manager, Judson's Programming",      'Programming',    '689-248-6768', ''),
    ('Foster Cronin',         'VP, Programming',                    'Programming',    '267-438-4371', ''),
    ('Geraldine Diaz',        'Programming Coordinator',            'Programming',    '352-942-4672', ''),
    ('Jovanna Hernandez',     'Director, Regional Programming',     'Programming',    '407-430-8939', ''),
    ('Mariah Roberts',        'Manager, Commercial Booking',        'Programming',    '352-634-0157', ''),
    ('Melissa Hopkins',       'Programming Coordinator',            'Programming',    '407-839-0119', ''),
    ('Toni Chandler',         'Manager, Regional Arts Programming', 'Programming',    '386-216-4493', ''),
    ('Zachary Hines',         'Manager, Commercial Booking',        'Programming',    '609-413-1869', ''),
    # Event Manager
    ('Grace Smith',           'Sales Manager, Events',      'Event Manager',  '850-728-8183', ''),
    ('Jenna Rogers',          'Director, Events',           'Event Manager',  '407-383-6008', ''),
    ('Kelsie Taylor',         'Sr. Sales Manager, Events',  'Event Manager',  '407-739-5909', ''),
    ('Robyn Pigozzi',         'Sr. Manager, Events',        'Event Manager',  '407-619-2609', ''),
    ('Sarah-Lynn Sharpton',   'Event Manager',              'Event Manager',  '334-740-9042', ''),
    ('Trevor Starr',          'Event Manager',              'Event Manager',  '321-289-6063', ''),
    # Education Team
    ('Brooke Saad',           'Manager, Education',         'Education Team', '407-409-1035', ''),
    ('Gabrielle Lawlor',      'Supervisor, SoA Education',  'Education Team', '',             ''),
    ('Khristy Chamberlain',   'Manager, Education',         'Education Team', '954-439-6620', ''),
    ('Ryan Simpson',          'Director, Education',        'Education Team', '847-951-9439', ''),
    ('Sara York',             'Sr. Manager, Education',     'Education Team', '334-618-8886', ''),
    ('Tati Bello',            'SOA Manager, Education',     'Education Team', '321-263-8004', ''),
    # Hospitality
    ('Dana Desposito',        'Supervisor, Craft Services', 'Hospitality',    '772-349-1347', ''),
    ('Jackie Einfeldt',       'Manager, Concession',        'Hospitality',    '321-304-0482', ''),
    ('Jenna Wickens',         'Manager, Backstage Catering','Hospitality',    '772-521-5521', ''),
    ('F&B Management',        'Management',                 'Hospitality',    '',             'foodbeveragemanagement@drphillipscenter.org'),
    # Guest Services
    ('Aaron Sandford-Wetherell','Sr. Manager, Guest Services','Guest Services','407-489-8620',''),
    ('Diana Mattoni',         'Manager, Front of House',    'Guest Services', '',             ''),
    ('Meghan Godber',         'Manager, Guest Services',    'Guest Services', '407-353-1593', ''),
    ('Charlie Robuck',        'Manager, Front of House',    'Guest Services', '910-520-3668', ''),
    ('Zakiya Smith-Dore',     'Director, Guest Services',   'Guest Services', '407-373-1949', ''),
    # Security
    ('Security Dept',         'Security',                   'Security',       '',             'security@drphillipscenter.org'),
    # Runners
    ('Anik Pariseleti',       'Runner', 'Runners', '', ''),
    ('David Becker',          'Runner', 'Runners', '', ''),
    ('Josh Cassady',          'Runner', 'Runners', '', ''),
    ('Kathy Wiebe',           'Runner', 'Runners', '', ''),
    ('Keith (KJ) Sales',      'Runner', 'Runners', '', ''),
    ('Kenzie Smith',          'Runner', 'Runners', '', ''),
    ("Kyle O'Toole",          'Runner', 'Runners', '', ''),
    ('Luke St. Jean',         'Runner (no alcohol)', 'Runners', '', ''),
    ('Matt McGregor',         'Runner (no people)',  'Runners', '', ''),
    ('Rick Luciano',          'Runner', 'Runners', '', ''),
    ('Sofia Rivera',          'Runner', 'Runners', '', ''),
]

# (section_key, label, sort_order, collapsible, icon)
FORM_SECTIONS_SEED = [
    ('show_info',        'SHOW INFORMATION',         1,  0, '◈'),
    ('arrival_parking',  'ARRIVAL & PARKING',        2,  1, '◈'),
    ('security',         'SECURITY',                 3,  1, '◈'),
    ('hospitality',      'HOSPITALITY',              4,  1, '◈'),
    ('front_of_house',   'FRONT OF HOUSE',           5,  1, '◈'),
    ('audio_section',    'AUDIO',                    6,  1, '◈'),
    ('video_section',    'VIDEO / PROJECTION',       7,  1, '◈'),
    ('backline_section', 'BACKLINE',                 8,  1, '◈'),
    ('stage_props',      'STAGE & PROPS',            9,  1, '◈'),
    ('wardrobe',         'WARDROBE',                 10, 1, '◈'),
    ('special_elements', 'SPECIAL / OTHER ELEMENTS', 11, 1, '◈'),
    ('labor_needs',      'LABOR NEEDS',              12, 1, '◈'),
    ('general_info',     'GENERAL INFORMATION',      13, 1, '◈'),
]

# (section_key, field_key, label, field_type, sort_order,
#  options_json, contact_dept, conditional_show_when,
#  help_text, placeholder, width_hint, is_notes_field)
FORM_FIELDS_SEED = [
    # ── Show Information ──────────────────────────────────────────────────────
    ('show_info', 'show_name',           'SHOW NAME',                  'text',             10,  None, None, None, None, '',                       'full',  0),
    ('show_info', 'show_date',           'SHOW DATE',                  'date',             20,  None, None, None, None, '',                       'half',  0),
    ('show_info', 'show_time',           'SHOW TIME(S)',               'text',             30,  None, None, None, None, 'e.g. 7pm and 9pm',       'half',  0),
    ('show_info', 'venue',               'VENUE',                      'text',             40,  None, None, None, None, '',                       'full',  0),
    ('show_info', 'production_manager',  'PRODUCTION MANAGER',         'contact_dropdown', 50,  None, 'Production',    None, None, '',            'full',  0),
    ('show_info', 'performance_company',  'PERFORMANCE COMPANY',        'text',             62,  None, None, None, None, 'Touring company / artist', 'full', 0),
    ('show_info', 'tour_manager',        'TOUR MANAGER',               'text',             60,  None, None, None, None, 'Name · email / phone',   'full',  0),
    ('show_info', 'promoter',            'PROMOTER',                   'text',             70,  None, None, None, None, '',                       'full',  0),
    ('show_info', 'additional_contacts', 'ADDITIONAL CONTACTS',        'textarea',         80,  None, None, None, None, 'Name, role, phone/email...', 'full', 0),
    ('show_info', 'programming',         'PROGRAMMING',                'contact_dropdown', 90,  None, 'Programming',   None, None, '',            'full',  0),
    ('show_info', 'events',              'EVENTS',                     'contact_dropdown', 100, None, 'Event Manager', None, None, '',            'full',  0),
    ('show_info', 'hospitality_contact', 'HOSPITALITY',                'contact_dropdown', 110, None, 'Hospitality',   None, None, '',            'full',  0),
    ('show_info', 'guest_services',      'GUEST SERVICES',             'contact_dropdown', 120, None, 'Guest Services',None, None, '',            'full',  0),
    ('show_info', 'radio_channel',       'RADIO CHANNEL',              'text',             130, None, None, None, None, "e.g. 16/Judson's",       'half',  0),
    ('show_info', 'rental_works',        'RENTAL WORKS?',              'yes_no',           150, None, None, None, None, '',                       'half',  0),
    ('show_info', 'rentalworks_order_num','RENTALWORKS ORDER #',       'text',             155, None, None, 'rental_works=Yes', None, 'Order number', 'half', 0),
    ('show_info', 'mix_position',        'MIX POSITION',               'text',             158, None, None, None, None, 'e.g. FOH',               'half',  0),
    ('show_info', 'show_length',         'SHOW LENGTH',                'text',             159, None, None, None, None, 'e.g. 1hr 45min',         'half',  0),
    ('show_info', 'budget_what',         'BUDGET / ESTIMATE — WHAT',   'text',             160, None, None, None, None, 'What',                   'half',  0),
    ('show_info', 'budget_amount',       'BUDGET / ESTIMATE — AMOUNT', 'text',             170, None, None, None, None, 'Amount',                 'half',  0),

    # ── Arrival & Parking ─────────────────────────────────────────────────────
    ('arrival_parking', 'access_time',                 'ACCESS TIME TO BUILDING',                  'text',     10,  None, None, None, None, 'e.g. 3:30pm',      'half', 0),
    ('arrival_parking', 'loading_dock',                'LOADING DOCK — WHICH BAY(S)?',             'select',   20,
        json.dumps(['-', 'N/A', 'Bay 1', 'Bay 2', 'Bay 3', 'Bay 4', 'Bay 5', 'Bay 1+2', 'Bay 1+2+3', 'Other — See Notes']),
        None, None, None, '', 'half', 0),
    ('arrival_parking', 'vehicle_type',                'VEHICLE TYPE',                             'select',   30,
        json.dumps(['-', 'dpc Van (15-passenger)', 'dpc Truck', 'Rental Vehicle', 'Other']),
        None, None, None, '', 'half', 0),
    ('arrival_parking', 'vehicle_notes',               'VEHICLE NOTES',                            'text',     35,  None, None, 'vehicle_type=Other', None, 'Describe vehicle...', 'half', 0),
    ('arrival_parking', 'runner_needed',               'RUNNER NEEDED?',                           'yes_no',   80,  None, None, None, None, '', 'third', 0),
    ('arrival_parking', 'rental_car_needed',           'RENTAL CAR NEEDED?',                       'yes_no',   90,  None, None, None, None, '', 'third', 0),
    ('arrival_parking', 'rental_drop_offs',            'RENTAL DROP-OFFS?',                        'yes_no',   100, None, None, None, None, '', 'third', 0),
    ('arrival_parking', 'runner_contact',              'RUNNER',                                   'contact_dropdown', 105, None, 'Runners', 'runner_needed=Yes', None, '', 'half', 0),
    ('arrival_parking', 'runner_time',                 'RUNNER PICKUP TIME',                       'text',     110, None, None, 'runner_needed=Yes', None, 'e.g. 2:00pm', 'half', 0),
    ('arrival_parking', 'runner_vehicle',              'RUNNER VEHICLE',                           'select',   120,
        json.dumps(['-', 'dpc Van', 'dpc Truck', 'Rental Vehicle', 'Other']),
        None, 'runner_needed=Yes', None, '', 'half', 0),
    ('arrival_parking', 'parking_validations',         'PARKING VALIDATIONS NEEDED?',              'yes_no',   130, None, None, None, None, '', 'half', 0),
    ('arrival_parking', 'parking_validations_count',   'HOW MANY?',                                'number',   140, None, None, 'parking_validations=Yes', None, '', 'half', 0),
    ('arrival_parking', 'special_accommodations',      'SPECIAL ACCOMMODATIONS NEEDED?',           'yes_no',   150, None, None, None, None, '', 'half', 0),
    ('arrival_parking', 'special_accommodations_details','DETAILS',                                'textarea', 160, None, None, 'special_accommodations=Yes', None, '', 'full', 0),
    ('arrival_parking', 'additional_space',            'ADDITIONAL HOLDING / REHEARSAL SPACE NEEDED?', 'yes_no', 170, None, None, None, None, '', 'full', 0),
    ('arrival_parking', 'additional_space_details',    'DETAILS',                                  'textarea', 180, None, None, 'additional_space=Yes', None, '', 'full', 0),
    ('arrival_parking', 'arrival_notes',               'ARRIVAL & PARKING NOTES',                  'textarea', 190, None, None, None, None, 'Additional arrival and parking notes...', 'full', 1),

    # ── Security ──────────────────────────────────────────────────────────────
    ('security', 'backstage_headcount',    'HOW MANY PEOPLE BACKSTAGE (Cast/Crew/Staff)?', 'number',   10, None, None, None, None, '0',          'half', 0),
    ('security', 'credentials_badges',    'CREDENTIALS / BADGES?',                         'select',   20,
        json.dumps(['-', 'Yes - Tour Provided', 'No - Use dpc Lanyards']),
        None, None, None, '', 'half', 0),
    ('security', 'extra_security',        'EXTRA SECURITY NEEDS?',                         'yes_no',   30, None, None, None, None, '',           'half', 0),
    ('security', 'extra_security_details','DETAILS',                                        'textarea', 40, None, None, 'extra_security=Yes', None, '', 'full', 0),
    ('security', 'security_meeting',      'SECURITY MEETING NEEDED?',                      'yes_no',   50, None, None, None, None, '',           'half', 0),
    ('security', 'security_meeting_time', 'SECURITY MEETING TIME',                         'text',     60, None, None, 'security_meeting=Yes', None, 'e.g. 5:30pm', 'half', 0),
    ('security', 'security_notes',        'SECURITY NOTES',                                'textarea', 70, None, None, None, None, 'Security notes...', 'full', 1),

    # ── Hospitality ───────────────────────────────────────────────────────────
    ('hospitality', 'food_beverage',         'SPECIFIC FOOD & BEVERAGE NEEDS?', 'yes_no',   10, None, None, None, None, '', 'half', 0),
    ('hospitality', 'food_beverage_details', 'DETAILS',                          'textarea', 20, None, None, 'food_beverage=Yes', None, '', 'full', 0),
    ('hospitality', 'allergies',             'ALLERGIES TO BE AWARE OF?',        'yes_no',   30, None, None, None, None, '', 'half', 0),
    ('hospitality', 'allergies_details',     'DETAILS',                          'textarea', 40, None, None, 'allergies=Yes', None, '', 'full', 0),
    ('hospitality', 'hospitality_notes',     'HOSPITALITY NOTES',                'textarea', 50, None, None, None, None, 'Hospitality notes...', 'full', 1),

    # ── Front of House ────────────────────────────────────────────────────────
    ('front_of_house', 'foh_contact',            'FOH CONTACT',              'text',     10, None, None, None, None, 'Name / contact info', 'half', 0),
    ('front_of_house', 'foh_activations',        'SPECIAL FOH ACTIVATIONS?', 'yes_no',   20, None, None, None, None, '',                    'half', 0),
    ('front_of_house', 'foh_activations_details','DETAILS',                  'textarea', 30, None, None, 'foh_activations=Yes', None, '', 'full', 0),
    ('front_of_house', 'foh_notes',              'FRONT-OF-HOUSE NOTES',     'textarea', 40, None, None, None, None, 'FOH notes...', 'full', 1),

    # ── Audio ─────────────────────────────────────────────────────────────────
    ('audio_section', 'audio_foh_engineer',   'FOH ENGINEER?',         'yes_no',   10, None, None, None, None, '',               'half', 0),
    ('audio_section', 'audio_microphones',    'MICROPHONES',           'select',   20,
        json.dumps(['-', 'Venue Provided', 'Tour Provided', 'N/A']),
        None, None, None, '', 'half', 0),
    ('audio_section', 'audio_mic_count',      'MIC COUNT',             'number',   30, None, None, None, None, '0',              'third', 0),
    ('audio_section', 'audio_mic_types',      'MIC TYPES',             'text',     40, None, None, None, None, 'e.g. SM58, DI',  'full',  0),
    ('audio_section', 'audio_monitors',       'MONITORS',              'select',   50,
        json.dumps(['-', 'Venue Provided', 'Tour Provided', 'In-Ears', 'N/A']),
        None, None, None, '', 'half', 0),
    ('audio_section', 'audio_inears',         'IN-EARS?',              'yes_no',   60, None, None, None, None, '',               'half', 0),
    ('audio_section', 'audio_playback',       'PLAYBACK?',             'yes_no',   70, None, None, None, None, '',               'half', 0),
    ('audio_section', 'audio_recording',      'RECORDING?',            'yes_no',   80, None, None, None, None, '',               'half', 0),
    ('audio_section', 'audio_notes',          'AUDIO NOTES',           'textarea', 90, None, None, None, None, 'Audio notes...', 'full', 1),

    # ── Video / Projection ───────────────────────────────────────────────────
    ('video_section', 'video_projector_needed', 'PROJECTOR / VIDEO NEEDED?', 'yes_no',   10, None, None, None, None, '', 'half', 0),
    ('video_section', 'video_notes',            'VIDEO NOTES',               'textarea', 20, None, None, None, None, 'Video/projection notes...', 'full', 1),

    # ── Backline ─────────────────────────────────────────────────────────────
    ('backline_section', 'backline_piano',         'PIANO?',                    'yes_no',   10, None, None, None, None, '', 'half', 0),
    ('backline_section', 'backline_piano_notes',   'PIANO DETAILS',             'text',     20, None, None, 'backline_piano=Yes', None, 'Type, tuning...', 'half', 0),
    ('backline_section', 'backline_tuning',        'PIANO TUNING NEEDED?',      'yes_no',   30, None, None, 'backline_piano=Yes', None, '', 'half', 0),
    ('backline_section', 'backline_tuning_time',   'TUNING TIME',               'text',     40, None, None, 'backline_tuning=Yes', None, 'e.g. 4:00pm', 'half', 0),
    ('backline_section', 'backline_own_gear',      'TOUR BRINGS OWN GEAR?',     'yes_no',   50, None, None, None, None, '', 'half', 0),
    ('backline_section', 'backline_own_gear_list', 'GEAR LIST',                 'textarea', 60, None, None, 'backline_own_gear=Yes', None, 'List tour gear...', 'full', 0),
    ('backline_section', 'backline_rental_needed', 'RENTAL GEAR NEEDED?',       'yes_no',   70, None, None, None, None, '', 'half', 0),
    ('backline_section', 'backline_notes',         'BACKLINE NOTES',            'textarea', 80, None, None, None, None, 'Backline notes...', 'full', 1),
    # Piano Tuning request panel (3.16.0) — a field type, so admins can move it.
    ('backline_section', 'piano_tuning_requests',  'PIANO TUNING',              'piano_tuning', 90, None, None, None, None, '', 'full', 0),

    # ── Stage & Props ─────────────────────────────────────────────────────────
    ('stage_props', 'stage_plot',              'STAGE PLOT?',               'yes_no',   10, None, None, None, None, '', 'half', 0),
    ('stage_props', 'music_stands',            'MUSIC STANDS?',             'yes_no',   20, None, None, None, None, '', 'half', 0),
    ('stage_props', 'musician_chairs',         'MUSICIAN CHAIRS?',          'yes_no',   30, None, None, None, None, '', 'half', 0),
    ('stage_props', 'other_equipment',         'OTHER EQUIPMENT?',          'yes_no',   40, None, None, None, None, '', 'half', 0),
    ('stage_props', 'other_equipment_list',    'EQUIPMENT LIST',            'textarea', 50, None, None, 'other_equipment=Yes', None, 'List required equipment...', 'full', 0),
    ('stage_props', 'stage_notes',             'STAGE & PROPS NOTES',       'textarea', 60, None, None, None, None, 'Stage notes...', 'full', 1),

    # ── Wardrobe ─────────────────────────────────────────────────────────────
    ('wardrobe', 'wardrobe_dressing_room', 'DRESSING ROOM NEEDED?',     'yes_no',   10, None, None, None, None, '', 'third', 0),
    ('wardrobe', 'wardrobe_equipment',     'WARDROBE EQUIPMENT?',        'yes_no',   20, None, None, None, None, '', 'third', 0),
    ('wardrobe', 'wardrobe_towels',        'TOWELS NEEDED?',             'yes_no',   30, None, None, None, None, '', 'third', 0),
    ('wardrobe', 'wardrobe_notes',         'WARDROBE NOTES',             'textarea', 40, None, None, None, None, 'Wardrobe notes...', 'full', 1),

    # ── Special / Other Elements ──────────────────────────────────────────────
    ('special_elements', 'special_elements_desc', 'SPECIAL ELEMENTS',      'textarea', 10, None, None, None, None, 'Describe any special requirements, effects, or elements...', 'full', 0),
    ('special_elements', 'haze_fog_needed',        'HAZE / FOG NEEDED?',    'yes_no',   20, None, None, None, None, '', 'half', 0),
    # Fire Watch request panel: a field type, so admins can move it.
    ('special_elements', 'fire_watch_requests',    'FIRE WATCH',            'fire_watch', 25, None, None, None, None, '', 'full', 0),
    ('special_elements', 'special_notes',          'SPECIAL NOTES',         'textarea', 30, None, None, None, None, 'Additional special notes...', 'full', 1),

    # ── Labor Needs ───────────────────────────────────────────────────────────
    ('labor_needs', 'labor_load_in',          'LOAD-IN LABOR?',            'yes_no',   10, None, None, None, None, '', 'third', 0),
    ('labor_needs', 'labor_show_call',        'SHOW CALL LABOR?',          'yes_no',   20, None, None, None, None, '', 'third', 0),
    ('labor_needs', 'labor_load_out',         'LOAD-OUT LABOR?',           'yes_no',   30, None, None, None, None, '', 'third', 0),
    ('labor_needs', 'labor_estimate_needed',  'ESTIMATE NEEDED?',          'yes_no',   40, None, None, None, None, '', 'half', 0),
    ('labor_needs', 'labor_notes',            'LABOR NOTES',               'textarea', 50, None, None, None, None, 'Labor requirements...', 'full', 1),

    # ── General Information ───────────────────────────────────────────────────
    ('general_info', 'load_in_needed',  'LOAD-IN TIME NEEDED?', 'yes_no',   10, None, None, None, None, '', 'full', 0),
    ('general_info', 'load_in_details', 'DETAILS',              'textarea', 20, None, None, 'load_in_needed=Yes', None, '', 'full', 0),
    ('general_info', 'general_notes',   'GENERAL NOTES',        'textarea', 30, None, None, None, None, 'General notes...', 'full', 1),
]

# (category_name, sort_order)
POSITION_CATEGORIES_SEED = [
    ('Audio',     10),
    ('Lighting',  20),
    ('Video',     30),
    ('Stage',     40),
    ('Other',     50),
]

# (category_name, position_name, sort_order)
JOB_POSITIONS_SEED = [
    ('Audio',    'A1',                    10),
    ('Audio',    'A2',                    20),
    ('Audio',    'Monitor Engineer',      30),
    ('Audio',    'RF Technician',         40),
    ('Audio',    'Audio Technician',      50),
    ('Lighting', 'Lighting Designer',     10),
    ('Lighting', 'Lighting Technician',   20),
    ('Lighting', 'Followspot Operator',   30),
    ('Video',    'Video Director',        10),
    ('Video',    'Video Technician',      20),
    ('Video',    'Camera Operator',       30),
    ('Stage',    'Stage Manager',         10),
    ('Stage',    'Stage Hand',            20),
    ('Stage',    'Fly Technician',        30),
    ('Other',    'Production Manager',    10),
    ('Other',    'Runner',                20),
]

APP_SETTINGS_SEED = [
    # Server
    ('app_port',              '5400'),
    # Syslog
    ('syslog_enabled',        '0'),
    ('syslog_host',           '127.0.0.1'),
    ('syslog_port',           '514'),
    ('syslog_facility',       'LOG_LOCAL0'),
    ('syslog_format',         'rfc3164'),
    # Venue list (JSON array)
    ('venue_list',            json.dumps(["Judson's Live", "Walt Disney Theater", "Alexis & Jim Pugh Theater", "Dr. Phillips CenterStage"])),
    # WiFi defaults
    ('wifi_network',          ''),
    ('wifi_password',         ''),
    # Upload limit
    ('upload_max_mb',         '20'),
    # Logo (base64 encoded image data, empty = no logo)
    ('logo_data',             ''),
]




def _seed_form_data(db):
    """Seed form_sections and form_fields if form_sections is empty."""
    if db.execute('SELECT COUNT(*) FROM form_sections').fetchone()[0] > 0:
        return

    section_id_map = {}
    for (section_key, label, sort_order, collapsible, icon) in FORM_SECTIONS_SEED:
        row = db.execute(
            """INSERT INTO form_sections
               (section_key, label, sort_order, collapsible, icon)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (section_key) DO NOTHING
               RETURNING id""",
            (section_key, label, sort_order, collapsible, icon)
        ).fetchone()
        if row is None:
            row = db.execute('SELECT id FROM form_sections WHERE section_key=%s',
                             (section_key,)).fetchone()
        section_id_map[section_key] = row['id']

    for row in FORM_FIELDS_SEED:
        (section_key, field_key, label, field_type, sort_order,
         options_json, contact_dept, conditional_show_when,
         help_text, placeholder, width_hint, is_notes_field) = row
        db.execute(
            """INSERT INTO form_fields
               (section_id, field_key, label, field_type, sort_order,
                options_json, contact_dept, conditional_show_when,
                help_text, placeholder, width_hint, is_notes_field)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (field_key) DO NOTHING""",
            (section_id_map[section_key], field_key, label, field_type, sort_order,
             options_json, contact_dept, conditional_show_when,
             help_text, placeholder, width_hint, is_notes_field)
        )
    print(f"  Seeded {len(FORM_SECTIONS_SEED)} sections and {len(FORM_FIELDS_SEED)} fields")


SCHEDULE_META_FIELDS_SEED = [
    # (field_key, label, field_type, advance_field_key, sort_order, width_hint)
    # wifi_network and wifi_code removed — WiFi comes from global Settings only
    ('radio_channel',    'RADIO CHANNEL',           'text', 'radio_channel', 30, 'half'),
    ('mix_position',     'MIX POSITION',            'text', 'mix_position',  40, 'half'),
    ('parking_security', 'PARKING & SECURITY INFO', 'text', None,            50, 'full'),
]


def _seed_schedule_meta_fields(db):
    """Seed schedule_meta_fields with defaults if the table is empty."""
    if db.execute('SELECT COUNT(*) FROM schedule_meta_fields').fetchone()[0] > 0:
        return
    for (fk, lbl, ft, afk, so, wh) in SCHEDULE_META_FIELDS_SEED:
        db.execute(
            """INSERT INTO schedule_meta_fields
               (field_key, label, field_type, advance_field_key, sort_order, width_hint)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (field_key) DO NOTHING""",
            (fk, lbl, ft, afk, so, wh)
        )
    print(f"  Seeded {len(SCHEDULE_META_FIELDS_SEED)} schedule meta fields")


def _seed_job_positions(db):
    """Seed position_categories and job_positions if position_categories is empty."""
    if db.execute('SELECT COUNT(*) FROM position_categories').fetchone()[0] > 0:
        return
    cat_id_map = {}
    for (cat_name, sort_order) in POSITION_CATEGORIES_SEED:
        cat_id_map[cat_name] = db.execute(
            'INSERT INTO position_categories (name, sort_order) VALUES (%s, %s) RETURNING id',
            (cat_name, sort_order)
        ).fetchone()['id']
    for (cat_name, pos_name, sort_order) in JOB_POSITIONS_SEED:
        db.execute(
            'INSERT INTO job_positions (category_id, name, sort_order) VALUES (%s, %s, %s)',
            (cat_id_map.get(cat_name), pos_name, sort_order)
        )
    print(f"  Seeded {len(POSITION_CATEGORIES_SEED)} position categories and {len(JOB_POSITIONS_SEED)} job positions")


def _seed_app_settings(db, app_schema):
    """Seed app_settings defaults if the table is empty (fresh install only —
    never back-fills keys into a live deployment). The one-time markers that the
    migration just wrote ('<what>:<app schema>') don't count."""
    if db.execute('SELECT COUNT(*) FROM app_settings WHERE key NOT LIKE %s',
                  (f'%:{app_schema}',)).fetchone()[0] > 0:
        return
    for (key, value) in APP_SETTINGS_SEED:
        db.execute(
            'INSERT INTO app_settings (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING',
            (key, value)
        )
    print(f"  Seeded {len(APP_SETTINGS_SEED)} app settings")


def _seed_contacts(db):
    """Seed the default contact list if the contacts table is empty."""
    if db.execute('SELECT COUNT(*) FROM contacts').fetchone()[0] > 0:
        return
    db.executemany(
        'INSERT INTO contacts (name, title, department, phone, email) VALUES (%s, %s, %s, %s, %s)',
        SEED_CONTACTS)
    print(f"  Seeded {len(SEED_CONTACTS)} contacts")


def _seed_admin_user(db):
    """Create admin/admin123 (forced password change) only when the users
    table is completely empty. users is the shared cross-app directory, so an
    install joining an existing directory never gets a default admin."""
    if db.execute('SELECT COUNT(*) FROM users').fetchone()[0] > 0:
        return False
    from werkzeug.security import generate_password_hash
    db.execute("""
        INSERT INTO users (username, password_hash, display_name, role, must_change_password)
        VALUES (%s, %s, %s, %s, 1)
        ON CONFLICT (username) DO NOTHING
    """, ('admin', generate_password_hash('admin123'), 'Administrator', 'admin'))
    return True


# Person-name key in SQL: the twin of app._name_key() (' '.join(s.split())
# .lower()). The whitespace class spells out Python's str.isspace() set —
# [[:space:]] follows the database locale (C.UTF-8 misses the NBSP a name
# pasted from Outlook carries) — so a name keys the same in SQL as in
# Python. idx_contacts_name_key indexes exactly pg_name_key('name'), and
# app._schedule_sync_hash matches contacts with it: both build the text
# here, so they can't drift apart (a different text = no index use).
_NAME_KEY_WS_SQL = (r"E'[\\t\\n\\v\\f\\r\\u001c-\\u001f \\u0085\\u00a0\\u1680"
                    r"\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]+'")


def pg_name_key(expr):
    """SQL for the name key of text expression `expr` (see above)."""
    return f"lower(btrim(regexp_replace({expr}, {_NAME_KEY_WS_SQL}, ' ', 'g')))"


PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    role TEXT DEFAULT 'user',
    theme TEXT DEFAULT 'dark',
    last_login TIMESTAMP,
    last_conn_path TEXT DEFAULT '',
    last_conn_ip TEXT DEFAULT '',
    last_conn_at TIMESTAMP,
    must_change_password INTEGER DEFAULT 0,
    email TEXT DEFAULT '',
    is_readonly INTEGER DEFAULT 0,
    email_confirmed INTEGER DEFAULT 1,
    pending_approval INTEGER DEFAULT 0,
    is_scheduler INTEGER DEFAULT 0,
    is_asset_manager INTEGER DEFAULT 0,
    is_piano_manager INTEGER DEFAULT 0,
    is_fire_watch_manager INTEGER DEFAULT 0,
    is_document_viewer INTEGER DEFAULT 0,
    viewer_venues TEXT DEFAULT NULL,
    viewer_doc_types TEXT DEFAULT NULL,
    -- Extra read-only grant for document viewers: when set, the viewer is also
    -- allowed to reach the (read-only) Labor Overview page in addition to /viewer.
    viewer_labor_overview INTEGER DEFAULT 0,
    -- Extra read-only grant for document viewers: when set, the viewer also gets
    -- a Show Calendar page limited to the shows their venue allow-list permits.
    viewer_show_calendar INTEGER DEFAULT 0,
    -- Per-user home dashboard layout preference.
    home_layout TEXT DEFAULT 'columns',    -- 'columns' | 'stacked'
    home_density TEXT DEFAULT 'normal',    -- 'normal'  | 'slim'
    -- Cross-application account flags. These live in the shared user
    -- directory so OTHER apps that point at the same database can read
    -- them. 321Theater itself never consults these columns, so they have
    -- no effect on anything in this app.
    is_app_user INTEGER DEFAULT 0,
    is_app_admin INTEGER DEFAULT 0,
    -- Account lock: when set, the user cannot log in and any active session
    -- is invalidated on the next role refresh. Purely a login gate — it does
    -- NOT delete or touch any data the user authored, so a locked account
    -- preserves the historical record on shows/events untouched.
    is_locked INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_sessions (
    sid         TEXT PRIMARY KEY,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    data        TEXT NOT NULL DEFAULT '{}',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_sessions_expires ON app_sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_app_sessions_user    ON app_sessions(user_id);

-- Connected apps: the OTHER apps that share this user directory. Each app
-- writes its own row when it starts (APP_ACCESS_GUIDE.md). 321Theater only
-- reads the list, and an admin can remove a row.
CREATE TABLE IF NOT EXISTS app_registry (
    app_key       TEXT PRIMARY KEY CHECK (app_key ~ '^[a-z][a-z0-9_-]{1,39}$'),
    name          TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    description   TEXT NOT NULL DEFAULT '' CHECK (length(description) <= 300),
    url           TEXT NOT NULL DEFAULT '' CHECK (length(url) <= 300),
    version       TEXT NOT NULL DEFAULT '' CHECK (length(version) <= 40),
    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- One row = this user may use this app. Written only by 321Theater. The other
-- apps read the answer from the view app_access_check (_ensure_access_view).
CREATE TABLE IF NOT EXISTS app_access (
    app_key    TEXT NOT NULL REFERENCES app_registry(app_key) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    granted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (app_key, user_id)
);
CREATE INDEX IF NOT EXISTS idx_app_access_user ON app_access(user_id);

CREATE TABLE IF NOT EXISTS shows (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    show_date DATE,
    show_time TEXT DEFAULT '',
    load_in_date DATE DEFAULT NULL,
    load_in_time TEXT DEFAULT '',
    load_out_date DATE DEFAULT NULL,
    load_out_time TEXT DEFAULT '',
    venue TEXT DEFAULT '',
    status TEXT DEFAULT 'active',
    advance_version INTEGER DEFAULT 0,
    schedule_version INTEGER DEFAULT 0,
    postnotes_version INTEGER DEFAULT 0,
    cast_count INTEGER DEFAULT NULL,
    crew_count INTEGER DEFAULT NULL,
    performance_company TEXT DEFAULT '',
    is_test INTEGER DEFAULT 0,
    -- Prism event status tag ('Hold', 'Confirmed', ...) for shows imported
    -- from Prism. Kept current by the Prism sync. NULL = not a Prism import.
    prism_status TEXT DEFAULT NULL,
    -- Per-show classification: 'show' (default) or 'event'. Drives the home
    -- screen accent color and the per-recipient show/event email filter.
    show_mode TEXT DEFAULT 'show',
    -- Date a user last restored the show from the archive (3.6.0). The
    -- auto-archiver gives a restored show the same grace period again,
    -- counted from this date, instead of re-archiving it within a minute.
    restored_on DATE DEFAULT NULL,
    -- Date the show was archived (3.51.0), cleared by a restore. Archived
    -- before one of its days = that day never happened (cancelled). NULL on
    -- an archived show = archived before 3.51.0 with no record of when.
    archived_on DATE DEFAULT NULL,
    -- 1 = an archived show that was CANCELLED and never happened (3.52.0):
    -- set automatically when a show is archived before its show date, and by
    -- hand on the show page / Settings -> Shows. Cleared by a restore. Left
    -- out of reports, asset demand and the timeline, like is_test.
    is_cancelled INTEGER DEFAULT 0,
    -- The first show date the production schedule was auto-issued for
    -- (3.81.0, app.run_schedule_auto_issue). NULL = not yet.
    schedule_auto_issued_for DATE DEFAULT NULL,
    -- 1 = a TENTATIVE show (3.79.0): a private draft (a long advance / a cost
    -- estimate, or a show a project isn't sure of yet). Seen only by its
    -- owner, the members of tentative_project_id and admins; everywhere else
    -- (board, Home, reports, labor scheduling, asset demand, e-mails, search)
    -- it does not exist. Confirming it clears the flag. No FKs on the owner /
    -- project columns (the same as the ALTERs that add them).
    -- A DELETED show (3.109.0) keeps everything and carries + 2: 2 = was an
    -- ordinary show, 3 = was a draft. Only admins can open or restore it.
    is_tentative INTEGER DEFAULT 0,
    deleted_at TIMESTAMP DEFAULT NULL,
    deleted_by INTEGER DEFAULT NULL,
    tentative_owner_id INTEGER DEFAULT NULL,
    tentative_project_id INTEGER DEFAULT NULL,
    -- A FOLLOWER schedule (3.79.0): this show's production schedule is a
    -- read-only copy of that show's, moved by schedule_follow_offset days,
    -- re-copied after every save there. NULL = its own schedule.
    schedule_follows_show_id INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    schedule_follow_offset INTEGER DEFAULT 0,
    -- Stale-draft reminder (app.run_stale_tentative_alerts): DB-clock time
    -- the admins were last told this tentative show had sat idle for
    -- stale_tentative_days. NULL = never. A draft touched AFTER this time
    -- may be reported again once it goes idle again.
    tentative_stale_alerted_at TIMESTAMP DEFAULT NULL,
    -- When (and by whom) the post-show labor was settled with "Settle Now"
    -- (3.6.0). NULL = not settled yet: no labor snapshot is taken until a
    -- person presses the button, and the Final Invoice bills no labor.
    labor_settled_at TIMESTAMP DEFAULT NULL,
    labor_settled_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    last_saved_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    last_saved_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS advance_data (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    field_value TEXT DEFAULT '',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(show_id, field_key)
);

CREATE TABLE IF NOT EXISTS schedule_rows (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    perf_id INTEGER DEFAULT NULL,
    day_date TEXT DEFAULT NULL,
    sort_order INTEGER DEFAULT 0,
    start_time TEXT DEFAULT '',
    end_time TEXT DEFAULT '',
    description TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    piano_tuning_id INTEGER DEFAULT NULL,
    fire_watch_id INTEGER DEFAULT NULL,
    highlight TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_schedule_rows_show ON schedule_rows(show_id);

-- Piano Tuning requests (3.9.0). A PM requests from the show page; the piano
-- manager (users.is_piano_manager) sends it to the vendor, sets the tuning
-- date/time (which owns one read-only production-schedule row,
-- schedule_rows.piano_tuning_id) and the cost (billed on the Final /
-- Combined Invoice).
CREATE TABLE IF NOT EXISTS piano_tunings (
    id             SERIAL PRIMARY KEY,
    show_id        INTEGER REFERENCES shows(id) ON DELETE CASCADE,
    purpose        TEXT DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'requested',
    location       TEXT DEFAULT '',
    piano          TEXT DEFAULT '',
    piano_asset_type_id INTEGER DEFAULT NULL,
    piano_asset_item_id INTEGER DEFAULT NULL,
    piano_vendor_id INTEGER DEFAULT NULL,
    cancel_requested_at TIMESTAMP DEFAULT NULL,
    cancel_requested_by INTEGER DEFAULT NULL,
    cancel_request_note TEXT DEFAULT '',
    requested_date DATE DEFAULT NULL,
    requested_time TEXT DEFAULT '',
    notes          TEXT DEFAULT '',
    vendor         TEXT DEFAULT '',
    tuning_date    DATE DEFAULT NULL,
    tuning_start   TEXT DEFAULT '',
    tuning_end     TEXT DEFAULT '',
    cost           DOUBLE PRECISION DEFAULT NULL,
    bill_on_invoice INTEGER DEFAULT 0,
    manager_notes  TEXT DEFAULT '',
    requested_by   INTEGER,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_at        TIMESTAMP DEFAULT NULL,
    sent_by        INTEGER,
    completed_at   TIMESTAMP DEFAULT NULL,
    updated_by     INTEGER,
    updated_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_piano_tunings_show ON piano_tunings(show_id);

-- Piano tuning vendors + their typical price (3.10.2), kept by the piano
-- manager on /piano-tuning. A tuning stores the picked id plus a name
-- snapshot in piano_tunings.vendor.
CREATE TABLE IF NOT EXISTS piano_vendors (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    typical_price DOUBLE PRECISION DEFAULT NULL,
    contact       TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    is_active     INTEGER DEFAULT 1,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Fire watches (fire_watch_module.py): the special effects permit of a show
-- (one PDF form) and the times when its one fire guard is there.
-- A PM requests from the show page or the fire watch manager
-- (users.is_fire_watch_manager) adds a House one (show_id NULL). A show watch
-- that is not cancelled owns one read-only schedule row for each time
-- (schedule_rows.fire_watch_id) and, with a cost, one external-rental line
-- (show_external_rentals.fire_watch_id).
CREATE TABLE IF NOT EXISTS fire_watches (
    id             SERIAL PRIMARY KEY,
    show_id        INTEGER REFERENCES shows(id) ON DELETE CASCADE,
    purpose        TEXT DEFAULT '',
    venue          TEXT DEFAULT '',
    watch_date     DATE NOT NULL,
    start_time     TEXT DEFAULT '',
    blocks         INTEGER NOT NULL DEFAULT 1,
    hours          INTEGER DEFAULT NULL,
    times          TEXT DEFAULT '',
    last_end       TIMESTAMP DEFAULT NULL,
    notices        TEXT DEFAULT '',
    effect         TEXT DEFAULT '',
    notes          TEXT DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'requested',
    notice_date    DATE DEFAULT NULL,
    rate_type      TEXT DEFAULT '',
    rate_amount    DOUBLE PRECISION DEFAULT NULL,
    permit_amount  DOUBLE PRECISION DEFAULT NULL,
    first_amount   DOUBLE PRECISION DEFAULT NULL,
    hour_amount    DOUBLE PRECISION DEFAULT NULL,
    price_mode     TEXT DEFAULT '',
    attachment_id  INTEGER DEFAULT NULL,
    cost           DOUBLE PRECISION DEFAULT NULL,
    cost_override  INTEGER DEFAULT 0,
    bill_on_invoice INTEGER DEFAULT 0,
    manager_notes  TEXT DEFAULT '',
    form_values    TEXT DEFAULT '{}',
    requested_by   INTEGER,
    requested_by_name TEXT DEFAULT '',
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    seen_at        TIMESTAMP DEFAULT NULL,
    sent_at        TIMESTAMP DEFAULT NULL,
    sent_by        INTEGER,
    completed_at   TIMESTAMP DEFAULT NULL,
    cancel_requested_at TIMESTAMP DEFAULT NULL,
    cancel_requested_by INTEGER DEFAULT NULL,
    cancel_request_note TEXT DEFAULT '',
    email_state    TEXT DEFAULT '',
    email_state_at TIMESTAMP DEFAULT NULL,
    emailed_at     TIMESTAMP DEFAULT NULL,
    emailed_by     INTEGER,
    emailed_to     TEXT DEFAULT '',
    updated_by     INTEGER,
    updated_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_fire_watches_show ON fire_watches(show_id);
CREATE INDEX IF NOT EXISTS idx_fire_watches_date ON fire_watches(watch_date);

CREATE TABLE IF NOT EXISTS schedule_meta (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    field_value TEXT DEFAULT '',
    UNIQUE(show_id, field_key)
);

CREATE TABLE IF NOT EXISTS post_show_notes (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    field_value TEXT DEFAULT '',
    UNIQUE(show_id, field_key)
);

CREATE TABLE IF NOT EXISTS show_performances (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    perf_date DATE,
    perf_time TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_show_performances_show ON show_performances(show_id, perf_date);

CREATE TABLE IF NOT EXISTS contacts (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT DEFAULT '',
    department TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    report_recipient     INTEGER DEFAULT 0,
    advance_recipient    INTEGER DEFAULT 0,
    production_recipient INTEGER DEFAULT 0,
    postnotes_recipient  INTEGER DEFAULT 0,
    system_recipient     INTEGER DEFAULT 0,
    venue_filter         TEXT DEFAULT NULL,
    mode_filter          TEXT DEFAULT NULL,
    user_id              INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
""" + f"""
-- Contacts by name key (PM cards): the schedule editor's 3 s poll hash
-- looks the Day PM contacts up by it.
CREATE INDEX IF NOT EXISTS idx_contacts_name_key ON contacts (({pg_name_key('name')}));
""" + """
CREATE TABLE IF NOT EXISTS export_log (
    id SERIAL PRIMARY KEY,
    show_id INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    export_type TEXT,
    version INTEGER,
    exported_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    exported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    filename TEXT DEFAULT '',
    pdf_data BYTEA,
    s3_key TEXT DEFAULT NULL,
    content_hash TEXT DEFAULT NULL,
    content_sha256 TEXT DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_export_log_show_type ON export_log(show_id, export_type, version);

CREATE TABLE IF NOT EXISTS form_sections (
    id SERIAL PRIMARY KEY,
    section_key TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0,
    collapsible INTEGER DEFAULT 1,
    icon TEXT DEFAULT '◈',
    default_open INTEGER DEFAULT 1,
    asset_category_id INTEGER REFERENCES asset_categories(id) ON DELETE SET NULL,
    retired_at TIMESTAMP DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS arts_groups (
    id                    SERIAL PRIMARY KEY,
    name                  TEXT UNIQUE NOT NULL,
    sort_order            INTEGER DEFAULT 0,
    primary_contact_name  TEXT DEFAULT '',
    primary_contact_email TEXT DEFAULT '',
    primary_contact_phone TEXT DEFAULT '',
    notes                 TEXT DEFAULT '',
    created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_internal           INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS arts_group_contacts (
    id             SERIAL PRIMARY KEY,
    arts_group_id  INTEGER NOT NULL REFERENCES arts_groups(id) ON DELETE CASCADE,
    name           TEXT DEFAULT '',
    email          TEXT DEFAULT '',
    phone          TEXT DEFAULT '',
    sort_order     INTEGER DEFAULT 0,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_agc_group ON arts_group_contacts(arts_group_id);

CREATE TABLE IF NOT EXISTS form_fields (
    id SERIAL PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES form_sections(id) ON DELETE CASCADE,
    field_key TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    field_type TEXT NOT NULL DEFAULT 'text',
    sort_order INTEGER DEFAULT 0,
    options_json TEXT DEFAULT NULL,
    contact_dept TEXT DEFAULT NULL,
    conditional_show_when TEXT DEFAULT NULL,
    help_text TEXT DEFAULT NULL,
    placeholder TEXT DEFAULT '',
    width_hint TEXT DEFAULT 'full',
    is_notes_field INTEGER DEFAULT 0,
    ai_hint TEXT DEFAULT NULL,
    display_as TEXT DEFAULT NULL,
    allow_multi INTEGER DEFAULT 0,
    auto_select_visible INTEGER DEFAULT 0,
    hide_from_pdf INTEGER DEFAULT 0,
    upload_button_only INTEGER DEFAULT 0,
    notes_content TEXT DEFAULT NULL,
    alert_departments TEXT DEFAULT NULL,
    alert_contact_ids TEXT DEFAULT NULL,
    pdf_template_id INTEGER DEFAULT NULL,
    retired_at TIMESTAMP DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS pdf_templates (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    pdf_data BYTEA,
    s3_key TEXT DEFAULT NULL,
    content_sha256 TEXT DEFAULT NULL,
    fields_json TEXT DEFAULT '[]',
    page_count INTEGER DEFAULT 1,
    created_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pdf_submissions (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    template_id INTEGER REFERENCES pdf_templates(id) ON DELETE SET NULL,
    template_fields_snapshot TEXT DEFAULT NULL,
    values_json TEXT DEFAULT '{}',
    status TEXT DEFAULT 'draft',
    last_saved_by INTEGER,
    last_saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(show_id, field_key)
);

CREATE TABLE IF NOT EXISTS field_alert_state (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    last_alerted_value TEXT DEFAULT NULL,
    last_alerted_hash  TEXT DEFAULT NULL,
    last_alerted_at    TIMESTAMP DEFAULT NULL,
    pending_value      TEXT DEFAULT NULL,
    pending_prev_value TEXT DEFAULT NULL,
    pending_hash       TEXT DEFAULT NULL,
    pending_updated_at TIMESTAMP DEFAULT NULL,
    pending_updated_by INTEGER,
    UNIQUE(show_id, field_key)
);
CREATE INDEX IF NOT EXISTS idx_field_alert_pending
    ON field_alert_state(pending_updated_at);

CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'system',
    title TEXT NOT NULL,
    body TEXT DEFAULT '',
    link_url TEXT DEFAULT NULL,
    show_id INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    field_key TEXT DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP DEFAULT NULL,
    emailed_at TIMESTAMP DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_show ON notifications(show_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread
    ON notifications(user_id, read_at);
CREATE INDEX IF NOT EXISTS idx_notifications_user_created
    ON notifications(user_id, created_at);

CREATE TABLE IF NOT EXISTS form_history (
    id SERIAL PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    form_type TEXT NOT NULL,
    saved_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    snapshot_json TEXT NOT NULL,
    note TEXT DEFAULT NULL,
    summary_json TEXT DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_form_history_show_type ON form_history(show_id, form_type);
CREATE INDEX IF NOT EXISTS idx_form_history_saved_by ON form_history(saved_by);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS user_clients (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ua_hash TEXT NOT NULL,
    user_agent TEXT DEFAULT '',
    browser TEXT DEFAULT '',
    os TEXT DEFAULT '',
    device TEXT DEFAULT '',
    screen_w INTEGER DEFAULT 0,
    screen_h INTEGER DEFAULT 0,
    viewport_w INTEGER DEFAULT 0,
    viewport_h INTEGER DEFAULT 0,
    dpr DOUBLE PRECISION DEFAULT 1,
    touch INTEGER DEFAULT 0,
    view_mode TEXT DEFAULT '',
    lang TEXT DEFAULT '',
    tz TEXT DEFAULT '',
    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    hits INTEGER DEFAULT 1,
    UNIQUE(user_id, ua_hash, screen_w, screen_h)
);
CREATE INDEX IF NOT EXISTS idx_user_clients_user ON user_clients(user_id, last_seen);

CREATE TABLE IF NOT EXISTS active_sessions (
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    show_id       INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    tab           TEXT NOT NULL DEFAULT 'advance',
    focused_field TEXT,
    last_seen     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    activity      TEXT,
    idle_secs     INTEGER,
    PRIMARY KEY (user_id, show_id)
);

-- Who's Online, every page (3.89.0): one row per open page load, pinged by
-- app.js every 30 s (60 s in a background tab) and marked left when the
-- page closes. A STATE only (activity / idle seconds), never input.
CREATE TABLE IF NOT EXISTS user_presence (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    page_key    TEXT NOT NULL,
    path        TEXT DEFAULT '',
    title       TEXT DEFAULT '',
    activity    TEXT,
    idle_secs   INTEGER,
    server      TEXT DEFAULT '',
    conn        TEXT DEFAULT '',
    ip          TEXT DEFAULT '',
    started_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    left_at     TIMESTAMP,
    PRIMARY KEY (user_id, page_key)
);
CREATE INDEX IF NOT EXISTS idx_user_presence_seen ON user_presence(last_seen);

CREATE TABLE IF NOT EXISTS show_comments (
    id         SERIAL PRIMARY KEY,
    show_id    INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    author_name TEXT DEFAULT '',
    body       TEXT NOT NULL,
    deleted_at TIMESTAMP,
    deleted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    edited_at  TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    chat_thread_id INTEGER DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_show_comments_show ON show_comments(show_id);

-- Messages (3.47.0, chat_module.py): private conversations between users.
-- A thread = a set of people (member_key = their sorted ids) + an optional
-- tagged show. post_to_comments 1 = every message sent in it is ALSO
-- inserted into that show's comments (show_comments.chat_thread_id).
CREATE TABLE IF NOT EXISTS chat_threads (
    id               SERIAL PRIMARY KEY,
    show_id          INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    member_key       TEXT NOT NULL DEFAULT '',
    post_to_comments INTEGER DEFAULT 0,
    created_by       INTEGER,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_message_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_message_id  INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_chat_threads_key ON chat_threads(member_key, show_id);
CREATE INDEX IF NOT EXISTS idx_chat_threads_show ON chat_threads(show_id);

CREATE TABLE IF NOT EXISTS chat_participants (
    thread_id    INTEGER NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    last_read_id INTEGER DEFAULT 0,
    emailed_up_to_id INTEGER DEFAULT 0,
    PRIMARY KEY (thread_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_chat_participants_user ON chat_participants(user_id);

-- Saved reports (3.48.0): a Reports tab + its filters, kept under a name by
-- one user. view_json = {tab, preset, params, show_text} (app.py
-- _saved_report_clean_view). A report SENT to someone is a separate row in
-- their list (sent_by / sent_by_name say who from), so later edits or a
-- delete by the sender never change it.
CREATE TABLE IF NOT EXISTS saved_reports (
    id           SERIAL PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    tab          TEXT NOT NULL,
    view_json    TEXT NOT NULL DEFAULT '{}',
    sent_by      INTEGER DEFAULT NULL,
    sent_by_name TEXT DEFAULT '',
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_saved_reports_user ON saved_reports(user_id);

-- Weekly e-mail of a saved report (3.107.0): the schedule, and one claimed
-- row per report, send date and person (report_emails.py).
CREATE TABLE IF NOT EXISTS saved_report_emails (
    report_id  INTEGER PRIMARY KEY REFERENCES saved_reports(id) ON DELETE CASCADE,
    enabled    INTEGER NOT NULL DEFAULT 0,
    weekday    INTEGER NOT NULL DEFAULT 0,
    send_time  TEXT NOT NULL DEFAULT '07:00',
    recipients TEXT NOT NULL DEFAULT '[]',
    skip_empty INTEGER NOT NULL DEFAULT 0,
    since      TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS saved_report_email_log (
    report_id  INTEGER NOT NULL REFERENCES saved_reports(id) ON DELETE CASCADE,
    send_date  DATE NOT NULL,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status     TEXT NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 1,
    message    TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (report_id, send_date, user_id)
);

-- Per-user email preferences for the inbox (3.47.0): a missing row = every
-- switch at its default (1). 321Theater's own table — never the shared users
-- table, whose columns other apps read.
CREATE TABLE IF NOT EXISTS user_notify_prefs (
    user_id         INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    email_messages  INTEGER DEFAULT 1,
    email_mentions  INTEGER DEFAULT 1,
    email_reminders INTEGER DEFAULT 1,
    email_tasks     INTEGER DEFAULT 1,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- remind_at is an absolute instant (TIMESTAMPTZ, compared with NOW()), the
-- author's private reminder on their own message. created_at is the DB clock.
CREATE TABLE IF NOT EXISTS chat_messages (
    id             SERIAL PRIMARY KEY,
    thread_id      INTEGER NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    user_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    author_name    TEXT DEFAULT '',
    kind           TEXT NOT NULL DEFAULT 'message',
    body           TEXT NOT NULL,
    comment_id     INTEGER DEFAULT NULL,
    remind_at      TIMESTAMPTZ DEFAULT NULL,
    remind_done_at TIMESTAMP DEFAULT NULL,
    remind_emailed_at TIMESTAMP DEFAULT NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages(thread_id, id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_remind ON chat_messages(user_id, remind_at);

CREATE TABLE IF NOT EXISTS show_attachments (
    id          SERIAL PRIMARY KEY,
    show_id     INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    filename    TEXT NOT NULL,
    mime_type   TEXT DEFAULT 'application/octet-stream',
    file_data   BYTEA,
    file_size   INTEGER DEFAULT 0,
    s3_key      TEXT DEFAULT NULL,
    field_key   TEXT DEFAULT NULL,
    description TEXT DEFAULT '',
    deleted_at    TIMESTAMP DEFAULT NULL,
    deleted_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    is_compressed INTEGER DEFAULT 0,
    content_sha256 TEXT DEFAULT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_show_attachments_show ON show_attachments(show_id);

CREATE TABLE IF NOT EXISTS advance_reads (
    id           SERIAL PRIMARY KEY,
    show_id      INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    version_read INTEGER DEFAULT 0,
    read_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(show_id, user_id)
);

CREATE TABLE IF NOT EXISTS schedule_meta_fields (
    id               SERIAL PRIMARY KEY,
    field_key        TEXT UNIQUE NOT NULL,
    label            TEXT NOT NULL,
    field_type       TEXT DEFAULT 'text',
    advance_field_key TEXT DEFAULT NULL,
    sort_order       INTEGER DEFAULT 0,
    width_hint       TEXT DEFAULT 'half',
    show_in_contacts INTEGER DEFAULT 0,
    retired_at       TIMESTAMP DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS schedule_templates (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS schedule_template_rows (
    id          SERIAL PRIMARY KEY,
    template_id INTEGER NOT NULL REFERENCES schedule_templates(id) ON DELETE CASCADE,
    sort_order  INTEGER DEFAULT 0,
    start_time  TEXT DEFAULT '',
    end_time    TEXT DEFAULT '',
    description TEXT DEFAULT '',
    notes       TEXT DEFAULT '',
    highlight   TEXT DEFAULT ''
);

-- Labor day presets: named sets of standing position calls applyable to a
-- show labor day (labor_preset_rows.quantity expands to N labor_requests).
CREATE TABLE IF NOT EXISTS labor_presets (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS labor_preset_rows (
    id           SERIAL PRIMARY KEY,
    preset_id    INTEGER NOT NULL REFERENCES labor_presets(id) ON DELETE CASCADE,
    sort_order   INTEGER DEFAULT 0,
    position_id  INTEGER REFERENCES job_positions(id) ON DELETE SET NULL,
    quantity     INTEGER DEFAULT 1,
    in_time      TEXT DEFAULT '',
    out_time     TEXT DEFAULT '',
    break_start  TEXT DEFAULT '',
    break_end    TEXT DEFAULT '',
    break2_start TEXT DEFAULT '',
    break2_end   TEXT DEFAULT '',
    notes        TEXT DEFAULT ''
);

-- ── Labor & Crew ──────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS position_categories (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL,
    is_venue   INTEGER DEFAULT 0,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pay_rate_levels (
    id                 SERIAL PRIMARY KEY,
    name               TEXT NOT NULL,
    hourly_rate        DOUBLE PRECISION DEFAULT 0.0,
    include_in_estimate INTEGER DEFAULT 1,
    sort_order         INTEGER DEFAULT 0,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_positions (
    id            SERIAL PRIMARY KEY,
    category_id   INTEGER REFERENCES position_categories(id) ON DELETE SET NULL,
    name          TEXT NOT NULL,
    override_rate DOUBLE PRECISION DEFAULT NULL,
    sort_order    INTEGER DEFAULT 0,
    is_training   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS labor_requests (
    id                        SERIAL PRIMARY KEY,
    show_id                   INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    position_id               INTEGER REFERENCES job_positions(id) ON DELETE SET NULL,
    work_date                 DATE,
    in_time                   TEXT DEFAULT '',
    out_time                  TEXT DEFAULT '',
    break_start               TEXT DEFAULT '',
    break_end                 TEXT DEFAULT '',
    requested_name            TEXT DEFAULT '',
    is_scheduled              INTEGER DEFAULT 0,
    is_training_shift         INTEGER DEFAULT 0,
    scheduled_crew_member_id  INTEGER,
    scheduled_by              INTEGER REFERENCES users(id) ON DELETE SET NULL,
    scheduled_at              TIMESTAMP,
    settlement_removed_at     TIMESTAMP DEFAULT NULL,
    sort_order                INTEGER DEFAULT 0,
    created_at                TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_labor_requests_show ON labor_requests(show_id);

CREATE TABLE IF NOT EXISTS crew_members (
    id             SERIAL PRIMARY KEY,
    name           TEXT NOT NULL,
    rate_level_id  INTEGER REFERENCES pay_rate_levels(id) ON DELETE SET NULL,
    sort_order     INTEGER DEFAULT 0,
    training_notes TEXT DEFAULT '',
    is_archived    INTEGER DEFAULT 0,
    archived_at    TIMESTAMP DEFAULT NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS crew_qualifications (
    crew_member_id INTEGER NOT NULL REFERENCES crew_members(id) ON DELETE CASCADE,
    position_id    INTEGER NOT NULL REFERENCES job_positions(id) ON DELETE CASCADE,
    status         INTEGER DEFAULT 2,
    PRIMARY KEY (crew_member_id, position_id)
);

CREATE TABLE IF NOT EXISTS labor_billable_items (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    cost_per_crew DOUBLE PRECISION DEFAULT 0.0,
    sort_order    INTEGER DEFAULT 0,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS show_labor_billable_items (
    show_id          INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    billable_item_id INTEGER NOT NULL REFERENCES labor_billable_items(id) ON DELETE CASCADE,
    PRIMARY KEY (show_id, billable_item_id)
);

-- Post-Show actual labor — a snapshot of the show's SCHEDULED labor lines that
-- the PM edits to bill ACTUALS, without ever touching the labor scheduler.
-- Pulled from the Post-Show tab: scheduled times are copied into the sched_*
-- columns (read-only reference), the PM enters the billable times in
-- in_time/out_time/break*. Blank actuals compute 0 hours → $0. pay_rate_snapshot
-- freezes the rate at pull time so later rate edits don't rewrite the invoice.
CREATE TABLE IF NOT EXISTS post_show_labor (
    id                 SERIAL PRIMARY KEY,
    show_id            INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    source_request_id  INTEGER REFERENCES labor_requests(id) ON DELETE SET NULL,
    position_id        INTEGER REFERENCES job_positions(id) ON DELETE SET NULL,
    work_date          DATE,
    sched_in_time      TEXT DEFAULT '',
    sched_out_time     TEXT DEFAULT '',
    sched_break_start  TEXT DEFAULT '',
    sched_break_end    TEXT DEFAULT '',
    sched_break2_start TEXT DEFAULT '',
    sched_break2_end   TEXT DEFAULT '',
    sched_crew_name    TEXT DEFAULT '',
    in_time            TEXT DEFAULT '',
    out_time           TEXT DEFAULT '',
    break_start        TEXT DEFAULT '',
    break_end          TEXT DEFAULT '',
    break2_start       TEXT DEFAULT '',
    break2_end         TEXT DEFAULT '',
    pay_rate_snapshot  DOUBLE PRECISION DEFAULT NULL,
    notes              TEXT DEFAULT '',
    is_added_hours     INTEGER DEFAULT 0,
    manual_hours       DOUBLE PRECISION DEFAULT NULL,
    crew_member_id     INTEGER,
    sort_order         INTEGER DEFAULT 0,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_post_show_labor_show ON post_show_labor(show_id);
CREATE INDEX IF NOT EXISTS idx_post_show_labor_source ON post_show_labor(source_request_id);

-- Per-day labor info for a show: the PM covering that day (when the show's
-- main PM is out) and day-specific notes. Both surface on the Labor Overview,
-- the Labor Scheduler, and the show's staffing tab. cover_pm stores the
-- contact NAME (same convention as the production_manager advance field).
CREATE TABLE IF NOT EXISTS show_labor_days (
    id         SERIAL PRIMARY KEY,
    show_id    INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    work_date  DATE NOT NULL,
    cover_pm   TEXT DEFAULT '',
    day_notes  TEXT DEFAULT '',
    updated_by INTEGER,
    updated_at TIMESTAMP,
    UNIQUE (show_id, work_date)
);

CREATE TABLE IF NOT EXISTS overhead_projects (
    id            SERIAL PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,
    description   TEXT DEFAULT '',
    client_name   TEXT DEFAULT '',
    billing_code  TEXT DEFAULT '',
    contact_name  TEXT DEFAULT '',
    contact_email TEXT DEFAULT '',
    contact_phone TEXT DEFAULT '',
    project_notes TEXT DEFAULT '',
    color         TEXT DEFAULT '',
    archived      INTEGER DEFAULT 0,
    sort_order    INTEGER DEFAULT 0,
    -- The Projects-module project this overhead project is the crew bucket
    -- for (3.66.0), or NULL for ordinary overhead work. One project, one
    -- bucket. A plain INTEGER, not an FK: pm_projects is created much later
    -- in this script and a forward reference fails on PostgreSQL. Deleting the
    -- project nulls this (projects_module) and keeps the bucket - its shifts
    -- are technicians' work history, which is never destroyed.
    pm_project_id INTEGER,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS overhead_labor_groups (
    id            SERIAL PRIMARY KEY,
    work_date     DATE NOT NULL,
    project_id    INTEGER REFERENCES overhead_projects(id) ON DELETE SET NULL,
    name          TEXT NOT NULL DEFAULT 'General',
    contact_name  TEXT DEFAULT '',
    contact_email TEXT DEFAULT '',
    contact_phone TEXT DEFAULT '',
    project_notes TEXT DEFAULT '',
    sort_order    INTEGER DEFAULT 0,
    -- Optional: the project task this crew is for (3.66.0). Plain INTEGER for
    -- the same forward-reference reason; a task deleted later leaves a stale
    -- id, which every reader tolerates (it LEFT JOINs live tasks only).
    pm_task_id    INTEGER,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS overhead_labor_requests (
    id                          SERIAL PRIMARY KEY,
    group_id                    INTEGER NOT NULL REFERENCES overhead_labor_groups(id) ON DELETE CASCADE,
    -- Provenance: which recurring template generated this row (NULL = manual).
    -- Plain INTEGER (not FK) because the templates table is defined later in
    -- this script and a forward reference fails on PostgreSQL. A stale id is
    -- harmless — we only use it to scope template-driven prunes / re-syncs.
    template_id                 INTEGER,
    work_date                   DATE NOT NULL,
    position_id                 INTEGER REFERENCES job_positions(id) ON DELETE SET NULL,
    in_time                     TEXT DEFAULT '',
    out_time                    TEXT DEFAULT '',
    break_start                 TEXT DEFAULT '',
    break_end                   TEXT DEFAULT '',
    requested_name              TEXT DEFAULT '',
    is_scheduled                INTEGER DEFAULT 0,
    is_training_shift           INTEGER DEFAULT 0,
    scheduled_crew_member_id    INTEGER,
    scheduled_by                INTEGER REFERENCES users(id) ON DELETE SET NULL,
    scheduled_at                TIMESTAMP,
    pay_rate_snapshot           DOUBLE PRECISION DEFAULT NULL,
    pay_rate_level_id_snapshot  INTEGER DEFAULT NULL,
    actual_in_time              TEXT DEFAULT '',
    actual_out_time             TEXT DEFAULT '',
    actual_break_start          TEXT DEFAULT '',
    actual_break_end            TEXT DEFAULT '',
    notes                       TEXT DEFAULT '',
    sort_order                  INTEGER DEFAULT 0,
    created_by                  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at                  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS overhead_labor_templates (
    id                     SERIAL PRIMARY KEY,
    name                   TEXT NOT NULL,
    position_id            INTEGER REFERENCES job_positions(id) ON DELETE SET NULL,
    quantity               INTEGER DEFAULT 1,
    days_of_week           TEXT DEFAULT '',
    start_date             DATE,
    end_date               DATE,
    in_time                TEXT DEFAULT '',
    out_time               TEXT DEFAULT '',
    break_start            TEXT DEFAULT '',
    break_end              TEXT DEFAULT '',
    default_group_name     TEXT DEFAULT 'Overhead',
    default_contact_name   TEXT DEFAULT '',
    default_contact_email  TEXT DEFAULT '',
    default_contact_phone  TEXT DEFAULT '',
    default_project_notes  TEXT DEFAULT '',
    is_active              INTEGER DEFAULT 1,
    last_generated_through DATE,
    sort_order             INTEGER DEFAULT 0,
    created_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_oh_groups_date ON overhead_labor_groups(work_date);
CREATE INDEX IF NOT EXISTS idx_oh_requests_date ON overhead_labor_requests(work_date);
CREATE INDEX IF NOT EXISTS idx_oh_requests_group ON overhead_labor_requests(group_id);

-- ── Audit & Versioning ────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS audit_log (
    id          SERIAL PRIMARY KEY,
    timestamp   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username    TEXT NOT NULL DEFAULT '',
    action      TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id   TEXT,
    show_id     INTEGER,
    show_name   TEXT,
    before_json TEXT,
    after_json  TEXT,
    ip_address  TEXT,
    detail      TEXT,
    no_change   INTEGER NOT NULL DEFAULT 0,
    undone_at   TIMESTAMP,
    undone_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    undone_by_log_id INTEGER REFERENCES audit_log(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_log_user_id ON audit_log(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_action  ON audit_log(action);
CREATE INDEX IF NOT EXISTS idx_audit_log_ts      ON audit_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_log_entity  ON audit_log(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_show_ts ON audit_log(show_id, timestamp);

CREATE TABLE IF NOT EXISTS comment_versions (
    id         SERIAL PRIMARY KEY,
    comment_id INTEGER NOT NULL REFERENCES show_comments(id) ON DELETE CASCADE,
    body       TEXT NOT NULL,
    edited_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    edited_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_comment_versions_comment ON comment_versions(comment_id);

CREATE TABLE IF NOT EXISTS email_send_log (
    id               SERIAL PRIMARY KEY,
    show_id          INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    pdf_type         TEXT NOT NULL,
    trigger_type     TEXT NOT NULL,
    days_before      INTEGER,
    sent_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_by          TEXT DEFAULT '',
    recipient_count  INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_email_send_log_show ON email_send_log(show_id, pdf_type, sent_at);

-- Email send failures: one row per address that failed to deliver, so the
-- admin can review bounces, invalid addresses, transient SMTP errors, etc.
-- The message itself (3.23.0): subject + text/HTML bodies + attachments,
-- one row per send (every recipient's log row points at it), so Settings →
-- Email can preview and resend it. Sign-in codes / reset / confirm links are
-- never kept (sensitive = 1, bodies empty). Bodies + attachments are purged
-- after email_body_retention_days (body_purged_at stamped, row kept).
CREATE TABLE IF NOT EXISTS email_messages (
    id             SERIAL PRIMARY KEY,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    subject        TEXT NOT NULL DEFAULT '',
    purpose        TEXT NOT NULL DEFAULT '',
    show_id        INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    body_text      TEXT DEFAULT NULL,
    body_html      TEXT DEFAULT NULL,
    high_priority  INTEGER DEFAULT 0,
    sensitive      INTEGER DEFAULT 0,
    body_purged_at TIMESTAMP DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_email_messages_created ON email_messages(created_at);

CREATE TABLE IF NOT EXISTS email_message_attachments (
    id          SERIAL PRIMARY KEY,
    message_id  INTEGER NOT NULL REFERENCES email_messages(id) ON DELETE CASCADE,
    filename    TEXT NOT NULL DEFAULT '',
    mimetype    TEXT NOT NULL DEFAULT 'application/octet-stream',
    size_bytes  INTEGER DEFAULT 0,
    data_gz     BYTEA
);
CREATE INDEX IF NOT EXISTS idx_email_message_attachments_msg ON email_message_attachments(message_id);

CREATE TABLE IF NOT EXISTS email_send_errors (
    id            SERIAL PRIMARY KEY,
    sent_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    recipient     TEXT DEFAULT '',
    subject       TEXT DEFAULT '',
    error_msg     TEXT DEFAULT '',
    smtp_code     TEXT DEFAULT '',
    pdf_type      TEXT DEFAULT '',
    show_id       INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    triggered_by  TEXT DEFAULT '',
    resolved      INTEGER DEFAULT 0,
    resolved_at   TIMESTAMP,
    resolved_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    message_id    INTEGER REFERENCES email_messages(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_email_send_errors_unresolved
    ON email_send_errors(resolved, sent_at);
CREATE INDEX IF NOT EXISTS idx_email_send_errors_recipient
    ON email_send_errors(recipient);

-- General outgoing-email log: one row per attempted send (recipient + result).
CREATE TABLE IF NOT EXISTS email_outbox_log (
    id            SERIAL PRIMARY KEY,
    sent_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    recipient     TEXT NOT NULL,
    subject       TEXT NOT NULL DEFAULT '',
    purpose       TEXT NOT NULL DEFAULT '',
    success       INTEGER NOT NULL DEFAULT 0,
    error_message TEXT DEFAULT '',
    triggered_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    message_id    INTEGER REFERENCES email_messages(id) ON DELETE SET NULL,
    smtp_code     TEXT DEFAULT '',
    show_id       INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    resend_of     INTEGER DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_email_outbox_log_sent ON email_outbox_log(sent_at DESC);

-- Per-venue logo overrides for PDF headers.
CREATE TABLE IF NOT EXISTS venue_logos (
    venue_name TEXT PRIMARY KEY,
    logo_data  TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Per-venue accent colors for PDF paperwork ('#rrggbb' hex, empty = app default).
-- banner_text_color (3.6.0) is the text printed ON the primary-colored bars,
-- empty = picked automatically for contrast.
CREATE TABLE IF NOT EXISTS venue_colors (
    venue_name        TEXT PRIMARY KEY,
    primary_color     TEXT NOT NULL DEFAULT '',
    secondary_color   TEXT NOT NULL DEFAULT '',
    banner_text_color TEXT NOT NULL DEFAULT '',
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Security sign-in sheet personnel names (security_module.py, one row per
-- expected person per show, printed with a blank signature column).
CREATE TABLE IF NOT EXISTS security_signin_names (
    id         SERIAL PRIMARY KEY,
    show_id    INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0,
    created_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ssn_show ON security_signin_names(show_id);

-- Spot sound-level integration (spot_module.py, 3.27.0). Which Spot sensors
-- (monitor ids from Spot's API) belong to each venue, matched against
-- shows.venue case- and space-insensitively. is_detect_ref marks the monitor
-- whose levels Spot uses to find the real curtain up/down (0 everywhere =
-- Spot's default, the first dB monitor).
CREATE TABLE IF NOT EXISTS spot_venue_monitors (
    venue_name    TEXT NOT NULL,
    monitor_id    INTEGER NOT NULL,
    monitor_name  TEXT DEFAULT '',
    unit          TEXT DEFAULT '',
    is_detect_ref INTEGER DEFAULT 0,
    PRIMARY KEY (venue_name, monitor_id)
);

-- One row per performance pulled from Spot. perf_key = 'perf:<performance
-- id>' or 'show:<show id>' for a show with no performance rows, unique on
-- its own so a show merge can move rows without a conflict. status:
-- pending / running (claimed_at = claim time, stale after 10 min) /
-- captured / no_data / error. sched_start, sched_end, monitor_ids = the
-- window + sensors asked for (a change makes the capture stale and it is
-- pulled again). stats_json = per-monitor stats as Spot returned them.
CREATE TABLE IF NOT EXISTS spot_captures (
    id              SERIAL PRIMARY KEY,
    show_id         INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    perf_id         INTEGER DEFAULT NULL,
    perf_key        TEXT NOT NULL UNIQUE,
    status          TEXT NOT NULL DEFAULT 'pending',
    error           TEXT DEFAULT NULL,
    attempts        INTEGER DEFAULT 0,
    claimed_at      TIMESTAMP DEFAULT NULL,
    last_attempt_at TIMESTAMP DEFAULT NULL,
    sched_start     TEXT DEFAULT NULL,
    sched_end       TEXT DEFAULT NULL,
    end_source      TEXT DEFAULT NULL,
    monitor_ids     TEXT DEFAULT NULL,
    report_start    TEXT DEFAULT NULL,
    report_end      TEXT DEFAULT NULL,
    stats_json      TEXT DEFAULT NULL,
    detection_json  TEXT DEFAULT NULL,
    attachment_id   INTEGER REFERENCES show_attachments(id) ON DELETE SET NULL,
    captured_at     TIMESTAMP DEFAULT NULL,
    captured_by     TEXT DEFAULT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_spot_captures_show ON spot_captures(show_id);

-- ── Guest survey comments (SANDBOXED — see guest_comments_module.py) ──────────

-- One row per upload of the weekly Qualtrics "Guest Experience Dashboard"
-- export (guest_comments_module.py, 3.62.0). Counts only — never comment
-- text — so the history panel can say what a file brought in and Delete can
-- undo a wrong file. parser_version stamps guest_survey.VERSION, so a row
-- imported by an older classifier is recognisable.
CREATE TABLE IF NOT EXISTS guest_survey_imports (
    id SERIAL PRIMARY KEY,
    filename TEXT DEFAULT '',
    imported_by INTEGER,
    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    parser_version INTEGER DEFAULT 0,
    rows_read INTEGER DEFAULT 0,
    comments_found INTEGER DEFAULT 0,
    comments_new INTEGER DEFAULT 0,
    comments_duplicate INTEGER DEFAULT 0,
    technical_new INTEGER DEFAULT 0,
    matched_new INTEGER DEFAULT 0,
    date_from DATE,
    date_to DATE,
    note TEXT DEFAULT ''
);

-- One row per free-text survey answer. The weekly pulls overlap, so
-- (response_id, field_key) is the dedup key: a re-uploaded week inserts
-- nothing and NEVER overwrites, which is what lets a hand-made show
-- assignment survive the next import. is_technical / sentiment / categories
-- / keywords are guest_survey.py's classification of comment_text, with
-- categories and keywords comma-joined (both come from a fixed vocabulary,
-- so no escaping is needed). venue_raw / show_raw / show_date / show_time
-- are the survey's own strings, kept as given so an unmatched comment can be
-- matched again later by hand or by a re-run.
--
-- show_id is ON DELETE SET NULL, not CASCADE, on purpose: deleting a show
-- must not destroy what guests told us — the comment simply becomes
-- unmatched again and can be reassigned. So guest_comments is NOT in
-- app.py's _SHOW_PURGE_TABLES, and a merge MOVES its rows to the keeper
-- (_SHOW_MERGE_MOVE_TABLES) rather than letting them go.
CREATE TABLE IF NOT EXISTS guest_comments (
    id SERIAL PRIMARY KEY,
    import_id INTEGER REFERENCES guest_survey_imports(id) ON DELETE SET NULL,
    response_id TEXT NOT NULL,
    field_key TEXT NOT NULL,
    comment_text TEXT DEFAULT '',
    venue_raw TEXT DEFAULT '',
    show_raw TEXT DEFAULT '',
    show_date DATE,
    show_time TEXT DEFAULT '',
    recorded_at TIMESTAMP,
    source_sentiment TEXT DEFAULT '',
    sentiment TEXT DEFAULT '',
    is_technical INTEGER DEFAULT 0,
    categories TEXT DEFAULT '',
    keywords TEXT DEFAULT '',
    show_id INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    match_method TEXT DEFAULT '',
    match_note TEXT DEFAULT '',
    is_hidden INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- 3.63.0, the AI review pass. ai_technical IS NULL means no model has
    -- read this comment, and that one fact is the whole safety story: every
    -- reader tests COALESCE(ai_technical, is_technical), so AI switched off,
    -- unreachable or never run is byte-for-byte the keyword behaviour, and
    -- "undo all AI" is one UPDATE that NULLs these six columns. The keyword
    -- verdict in is_technical / categories is NEVER overwritten -- the two
    -- opinions sit side by side, which is also what lets the settings page
    -- show what the model changed its mind about. ai_areas holds category
    -- KEYS, comma-joined like `categories`; ai_note is the model's one line
    -- of reasoning (shown to an admin, never e-mailed or logged);
    -- ai_prompt_version stamps ai_module.PROMPT_VERSION so a prompt change
    -- can re-read what an older prompt judged. Listed last so a fresh
    -- install and an upgraded database keep the same column order.
    ai_technical INTEGER,
    ai_areas TEXT DEFAULT '',
    ai_note TEXT DEFAULT '',
    ai_model TEXT DEFAULT '',
    ai_prompt_version INTEGER,
    ai_at TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_guest_comments_response ON guest_comments(response_id, field_key);
CREATE INDEX IF NOT EXISTS idx_guest_comments_show ON guest_comments(show_id);
CREATE INDEX IF NOT EXISTS idx_guest_comments_date ON guest_comments(show_date);

-- 3.71.0: the comments the AI (or, with AI off, the keyword filter) ruled
-- NOT technical are deleted -- the owner wants no non-technical comment kept.
-- The key (the survey's response id + question key) is what stops next
-- week's overlapping export bringing the answer back to be read again.
-- 3.73.0, the owner's call: a discard also keeps a COPY of the comment and
-- the verdicts (text, survey venue / show / date, the keyword and AI
-- verdicts, the AI's reason, model and read time, who decided) for the
-- "Kept / discarded" CSV -- it is never shown on a show, in a report or to
-- the AI again. Start over clears it with everything else. Rows discarded
-- before 3.73.0 have only the key.
CREATE TABLE IF NOT EXISTS guest_comment_discards (
    response_id TEXT NOT NULL,
    field_key TEXT NOT NULL,
    discarded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    comment_text TEXT DEFAULT '',
    venue_raw TEXT DEFAULT '',
    show_raw TEXT DEFAULT '',
    show_date DATE,
    show_time TEXT DEFAULT '',
    sentiment TEXT DEFAULT '',
    keyword_technical INTEGER,
    ai_technical INTEGER,
    ai_note TEXT DEFAULT '',
    ai_model TEXT DEFAULT '',
    ai_at TIMESTAMP,
    discarded_by TEXT DEFAULT '',
    import_id INTEGER,
    PRIMARY KEY (response_id, field_key)
);

-- Survey venue string (the venue_key() form — lowercased, whitespace
-- collapsed) to the app's own venue name. is_ignored = 1 drops every comment
-- from that venue at import time, which is how rows for things that are not
-- a venue at all (EVENT PARKING) are kept out of the data.
CREATE TABLE IF NOT EXISTS guest_venue_map (
    survey_venue TEXT PRIMARY KEY,
    venue_name TEXT DEFAULT '',
    is_ignored INTEGER DEFAULT 0
);

-- ── Asset Manager ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS warehouse_locations (
    id         SERIAL PRIMARY KEY,
    name       TEXT UNIQUE NOT NULL,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS asset_categories (
    id                 SERIAL PRIMARY KEY,
    name               TEXT NOT NULL,
    sort_order         INTEGER DEFAULT 0,
    is_external_rental INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS asset_types (
    id               SERIAL PRIMARY KEY,
    category_id      INTEGER NOT NULL REFERENCES asset_categories(id) ON DELETE CASCADE,
    parent_type_id   INTEGER REFERENCES asset_types(id) ON DELETE SET NULL,
    name             TEXT NOT NULL,
    manufacturer     TEXT DEFAULT '',
    model            TEXT DEFAULT '',
    photo            BYTEA,
    photo_mime       TEXT DEFAULT '',
    photo_s3_key     TEXT DEFAULT NULL,
    content_sha256   TEXT DEFAULT NULL,
    storage_location TEXT DEFAULT '',
    rental_cost      DOUBLE PRECISION DEFAULT 0.0,
    weekly_rate      DOUBLE PRECISION DEFAULT 0.0,
    reserve_count    INTEGER DEFAULT 0,
    is_consumable    INTEGER DEFAULT 0,
    is_system        INTEGER DEFAULT 0,
    is_package       INTEGER DEFAULT 0,
    is_kit           INTEGER DEFAULT 0,
    track_quantity   INTEGER DEFAULT 1,
    supplier_name    TEXT DEFAULT '',
    supplier_contact TEXT DEFAULT '',
    is_retired       INTEGER DEFAULT 0,
    retired_at       TIMESTAMP DEFAULT NULL,
    hide_from_pm     INTEGER DEFAULT 0,
    allow_unit_selection INTEGER DEFAULT 0,
    sort_order       INTEGER DEFAULT 0,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ext_rate         DOUBLE PRECISION DEFAULT 0,
    ext_rate_basis   TEXT DEFAULT 'flat',
    description      TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS asset_items (
    id                      SERIAL PRIMARY KEY,
    asset_type_id           INTEGER NOT NULL REFERENCES asset_types(id) ON DELETE CASCADE,
    barcode                 TEXT DEFAULT '',
    status                  TEXT DEFAULT 'available',
    condition               TEXT DEFAULT 'good',
    year_purchased          INTEGER DEFAULT NULL,
    purchase_value          DOUBLE PRECISION DEFAULT NULL,
    depreciation_years      INTEGER DEFAULT NULL,
    warranty_expires        DATE DEFAULT NULL,
    depreciation_start_date DATE DEFAULT NULL,
    replacement_cost        DOUBLE PRECISION DEFAULT NULL,
    is_container            INTEGER DEFAULT 0,
    container_item_id       INTEGER REFERENCES asset_items(id) ON DELETE SET NULL,
    system_type_id          INTEGER REFERENCES asset_types(id) ON DELETE SET NULL,
    sort_order              INTEGER DEFAULT 0,
    created_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS asset_logs (
    id            SERIAL PRIMARY KEY,
    asset_item_id INTEGER NOT NULL REFERENCES asset_items(id) ON DELETE CASCADE,
    user_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    log_date      DATE NOT NULL,
    log_type      TEXT NOT NULL DEFAULT 'note',
    body          TEXT NOT NULL DEFAULT '',
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    piano_tuning_id INTEGER DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS asset_maintenance (
    id            SERIAL PRIMARY KEY,
    asset_item_id INTEGER NOT NULL REFERENCES asset_items(id) ON DELETE CASCADE,
    removed_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason        TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    status        TEXT DEFAULT 'in_progress',
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at   TIMESTAMP
);

CREATE TABLE IF NOT EXISTS show_assets (
    id             SERIAL PRIMARY KEY,
    show_id        INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    asset_type_id  INTEGER NOT NULL REFERENCES asset_types(id) ON DELETE CASCADE,
    asset_item_id  INTEGER REFERENCES asset_items(id) ON DELETE SET NULL,
    quantity       INTEGER DEFAULT 1,
    rental_start   DATE,
    rental_end     DATE,
    locked_price   DOUBLE PRECISION DEFAULT 0.0,
    original_locked_price DOUBLE PRECISION DEFAULT NULL,
    is_hidden      INTEGER DEFAULT 0,
    notes          TEXT DEFAULT '',
    added_by       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    rate_company   TEXT DEFAULT NULL
);

-- Special asset rates per Performance Company (3.8.0). company holds the
-- advance field's dropdown value, matched case/space-insensitively.
-- 3.19.0: each row is in effect for a month range (start_month / end_month
-- = the 1st of the month, NULL = open; end runs to that month's last day),
-- so one company can hold several non-overlapping periods per type (a
-- contract rate entered ahead of time). Keyed by id since then.
CREATE TABLE IF NOT EXISTS asset_company_rates (
    id            SERIAL PRIMARY KEY,
    asset_type_id INTEGER NOT NULL REFERENCES asset_types(id) ON DELETE CASCADE,
    company       TEXT NOT NULL,
    rental_cost   DOUBLE PRECISION DEFAULT 0.0,
    weekly_rate   DOUBLE PRECISION DEFAULT 0.0,
    start_month   DATE DEFAULT NULL,
    end_month     DATE DEFAULT NULL,
    updated_by    INTEGER,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_asset_company_rates_type ON asset_company_rates(asset_type_id);

CREATE TABLE IF NOT EXISTS show_external_rentals (
    id           SERIAL PRIMARY KEY,
    show_id      INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    description  TEXT NOT NULL DEFAULT '',
    cost         DOUBLE PRECISION DEFAULT 0.0,
    pdf_data     BYTEA,
    pdf_filename TEXT DEFAULT '',
    s3_key       TEXT DEFAULT NULL,
    content_sha256 TEXT DEFAULT NULL,
    sort_order   INTEGER DEFAULT 0,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    piano_tuning_id INTEGER DEFAULT NULL,
    fire_watch_id INTEGER DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_show_external_rentals_show ON show_external_rentals(show_id);

-- External or IATSE labor billed to a show by an outside vendor (3.92.0).
-- Counted as LABOR by both labor billing engines, never as a rental.
-- The paperwork file (PDF, Excel, ODS or CSV) is file_store kind labor_files.
CREATE TABLE IF NOT EXISTS show_external_labor (
    id             SERIAL PRIMARY KEY,
    show_id        INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    description    TEXT NOT NULL DEFAULT '',
    vendor         TEXT DEFAULT '',
    work_date      DATE,
    cost           DOUBLE PRECISION DEFAULT 0,
    file_data      BYTEA,
    file_name      TEXT DEFAULT '',
    mime_type      TEXT DEFAULT '',
    s3_key         TEXT DEFAULT NULL,
    content_sha256 TEXT DEFAULT NULL,
    sort_order     INTEGER DEFAULT 0,
    created_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_show_external_labor_show ON show_external_labor(show_id);

CREATE TABLE IF NOT EXISTS asset_type_system_members (
    system_type_id    INTEGER NOT NULL REFERENCES asset_types(id) ON DELETE CASCADE,
    component_type_id INTEGER NOT NULL REFERENCES asset_types(id) ON DELETE CASCADE,
    sort_order        INTEGER DEFAULT 0,
    quantity          INTEGER DEFAULT 1,
    PRIMARY KEY (system_type_id, component_type_id)
);

CREATE INDEX IF NOT EXISTS idx_show_assets_show   ON show_assets(show_id);
CREATE INDEX IF NOT EXISTS idx_show_assets_type   ON show_assets(asset_type_id);
CREATE INDEX IF NOT EXISTS idx_asset_items_type   ON asset_items(asset_type_id);
CREATE INDEX IF NOT EXISTS idx_asset_maint_item   ON asset_maintenance(asset_item_id);
CREATE INDEX IF NOT EXISTS idx_asset_logs_item    ON asset_logs(asset_item_id);
CREATE INDEX IF NOT EXISTS idx_asset_logs_date    ON asset_logs(log_date);
CREATE INDEX IF NOT EXISTS idx_sys_members_comp   ON asset_type_system_members(component_type_id);

-- ── User Registration & Recovery ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS user_pending_registration (
    id             SERIAL PRIMARY KEY,
    username       TEXT UNIQUE NOT NULL,
    display_name   TEXT DEFAULT '',
    email          TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    confirm_token  TEXT UNIQUE NOT NULL,
    token_expires  TIMESTAMP NOT NULL,
    email_confirmed INTEGER DEFAULT 0,
    admin_approved  INTEGER DEFAULT 0,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token      TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    used       INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- One-time codes for the public VPS gateway pre-auth (keyed by email, no FK
-- because users.email is not unique and may match several rows)
CREATE TABLE IF NOT EXISTS gateway_otp_codes (
    id         SERIAL PRIMARY KEY,
    email      TEXT NOT NULL,
    code_hash  TEXT NOT NULL,
    client_ip  TEXT DEFAULT '',
    expires_at TIMESTAMP NOT NULL,
    attempts   INTEGER DEFAULT 0,
    used       INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_gateway_otp_email ON gateway_otp_codes(email);

-- ── Site-Wide Messaging ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS site_messages (
    id              SERIAL PRIMARY KEY,
    title           TEXT NOT NULL DEFAULT '',
    body_html       TEXT NOT NULL DEFAULT '',
    msg_type        TEXT NOT NULL DEFAULT 'motd',
    is_active       INTEGER DEFAULT 1,
    show_on_login   INTEGER DEFAULT 0,
    dismissible_by  TEXT DEFAULT 'user',
    expires_at      TIMESTAMP,
    scheduled_for   TIMESTAMP,
    created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    audience        TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS site_message_dismissals (
    message_id   INTEGER NOT NULL REFERENCES site_messages(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dismissed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS site_message_views (
    message_id   INTEGER NOT NULL REFERENCES site_messages(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    seen_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (message_id, user_id)
);

-- Maintenance notices (3.2.0): an announcement that can be emailed (optionally
-- high priority) to audience groups and posted as a site_messages banner, then
-- closed out with a work-completed email. audience = JSON list of group keys
-- (admin, staff, user, viewer). message_id / completion_message_id point at
-- the banners this notice posted; the banner rows live in the shared schema.
CREATE TABLE IF NOT EXISTS maintenance_notices (
    id                          SERIAL PRIMARY KEY,
    title                       TEXT NOT NULL DEFAULT '',
    body_html                   TEXT NOT NULL DEFAULT '',
    window_start                TIMESTAMP,
    window_end                  TIMESTAMP,
    audience                    TEXT NOT NULL DEFAULT '[]',
    extra_recipients            TEXT NOT NULL DEFAULT '',
    email_subject               TEXT NOT NULL DEFAULT '',
    high_priority               INTEGER DEFAULT 1,
    message_id                  INTEGER REFERENCES site_messages(id) ON DELETE SET NULL,
    notice_sent_at              TIMESTAMP,
    notice_sent_by              INTEGER REFERENCES users(id) ON DELETE SET NULL,
    notice_sent_count           INTEGER DEFAULT 0,
    notice_send_error           TEXT NOT NULL DEFAULT '',
    completed_at                TIMESTAMP,
    completed_by                INTEGER REFERENCES users(id) ON DELETE SET NULL,
    completion_subject          TEXT NOT NULL DEFAULT '',
    completion_body_html        TEXT NOT NULL DEFAULT '',
    completion_audience         TEXT NOT NULL DEFAULT '[]',
    completion_extra_recipients TEXT NOT NULL DEFAULT '',
    completion_high_priority    INTEGER DEFAULT 1,
    completion_message_id       INTEGER REFERENCES site_messages(id) ON DELETE SET NULL,
    completion_sent_at          TIMESTAMP,
    completion_sent_count       INTEGER DEFAULT 0,
    completion_send_error       TEXT NOT NULL DEFAULT '',
    created_by                  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at                  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at                  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_maintenance_notices_created ON maintenance_notices(created_at);

-- ── Asset Dashboard ───────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS asset_dashboards (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL DEFAULT 'My Dashboard',
    is_public   INTEGER DEFAULT 0,
    public_slug TEXT UNIQUE,
    layout      TEXT DEFAULT 'combined',
    config_json TEXT DEFAULT '{}',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_asset_dashboards_user ON asset_dashboards(user_id);

-- ── AI Session Tracking ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS ai_sessions (
    id           SERIAL PRIMARY KEY,
    user_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    show_id      INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    started_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at     TIMESTAMP,
    status       TEXT DEFAULT 'running',
    kind         TEXT DEFAULT 'extract',
    heartbeat_at TIMESTAMP,
    test_mode    INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_ai_sessions_status ON ai_sessions(status);

-- AI job queue (3.55.0, ai_module.py). Every AI call is a row here, claimed
-- FOR UPDATE SKIP LOCKED only by a worker whose OWN local Ollama answers
-- (Ollama is localhost-only). All timestamps are the DB clock (NOW()).
CREATE TABLE IF NOT EXISTS ai_jobs (
    id               SERIAL PRIMARY KEY,
    kind             TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'queued',
    test_mode        INTEGER NOT NULL DEFAULT 0,
    requested_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    show_id          INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    target_host      TEXT,
    period_start     DATE,
    period_end       DATE,
    with_labor       INTEGER NOT NULL DEFAULT 0,
    auto             INTEGER NOT NULL DEFAULT 0,
    stage            TEXT,
    progress_done    INTEGER DEFAULT 0,
    progress_total   INTEGER DEFAULT 0,
    claimed_by       TEXT,
    claimed_instance TEXT,
    model            TEXT,
    ran_on           TEXT,
    attempts         INTEGER NOT NULL DEFAULT 0,
    ai_session_id    INTEGER,
    input_hash       TEXT,
    prompt_version   INTEGER,
    show_ids         TEXT,
    payload_json     TEXT,
    result_json      TEXT,
    partial          INTEGER NOT NULL DEFAULT 0,
    error_code       TEXT,
    message          TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    model_hash       TEXT,
    transcript_json  TEXT,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    queued_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    started_at       TIMESTAMP,
    heartbeat_at     TIMESTAMP,
    finished_at      TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ai_jobs_status ON ai_jobs(status, kind);
CREATE INDEX IF NOT EXISTS idx_ai_jobs_weekly ON ai_jobs(kind, period_start, period_end, with_labor);

-- Daily security rundown ledger (3.103.0): one row per send date, claimed
-- with INSERT … ON CONFLICT before anything is made or sent.
CREATE TABLE IF NOT EXISTS security_rundown_log (
    send_date    DATE PRIMARY KEY,
    rundown_date DATE NOT NULL,
    status       TEXT NOT NULL DEFAULT 'preparing',
    attempts     INTEGER NOT NULL DEFAULT 1,
    shows        INTEGER DEFAULT 0,
    recipients   INTEGER DEFAULT 0,
    message      TEXT,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Weekly summary e-mail ledger (3.55.0): one row per week, claimed with
-- INSERT … ON CONFLICT DO NOTHING before anything is generated or sent.
CREATE TABLE IF NOT EXISTS ai_weekly_email_log (
    period_end   DATE PRIMARY KEY,
    period_start DATE,
    job_id       INTEGER REFERENCES ai_jobs(id) ON DELETE SET NULL,
    status       TEXT NOT NULL DEFAULT 'preparing',
    recipients   INTEGER DEFAULT 0,
    message      TEXT,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_at      TIMESTAMP
);

-- Settings → AI → Chat (3.96.0): each admin's OWN conversation with the
-- local Ollama or the AI node. Private: never in audit, syslog or snapshots.
CREATE TABLE IF NOT EXISTS ai_chat_messages (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL DEFAULT '',
    target     TEXT,
    model      TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ai_chat_messages_user ON ai_chat_messages(user_id, id);

-- ── Cluster Heartbeat (multi-server leader election) ──────────────────────────

CREATE TABLE IF NOT EXISTS cluster_instances (
    instance_id TEXT PRIMARY KEY,
    ip          TEXT NOT NULL,
    hostname    TEXT,
    port        INTEGER,
    app_version TEXT,
    started_at  TIMESTAMP,
    last_seen   TIMESTAMP NOT NULL,
    ai_state    TEXT,
    ai_checked_at TIMESTAMP,
    public_url  TEXT
);

CREATE INDEX IF NOT EXISTS idx_cluster_instances_last_seen ON cluster_instances(last_seen);

-- Sign-in rate limit counters (3.101.0, rate_store.py): one count for all
-- workers and servers. Expired rows are trimmed by the hourly maintenance.
CREATE TABLE IF NOT EXISTS rate_limits (
    key         TEXT PRIMARY KEY,
    hits        INTEGER NOT NULL DEFAULT 0,
    expires_at  TIMESTAMPTZ NOT NULL
);

-- "Switch server" hand-off tokens (3.56.0). One row per click: only the
-- SHA-256 of the 256-bit token is stored, it lives 60 s (DB clock), is
-- redeemable once and only on the server whose CLUSTER_SELF_URL it names.
-- The hourly maintenance trims old rows.
CREATE TABLE IF NOT EXISTS session_handoffs (
    id           SERIAL PRIMARY KEY,
    token_hash   TEXT UNIQUE NOT NULL,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    sid          TEXT NOT NULL,
    target_url   TEXT NOT NULL,
    from_url     TEXT DEFAULT '',
    next_path    TEXT DEFAULT '/',
    requester_ip TEXT DEFAULT '',
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at   TIMESTAMP NOT NULL,
    used_at      TIMESTAMP,
    used_ip      TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_session_handoffs_expires ON session_handoffs(expires_at);

-- Ids (SHA-256) of the sessions 321Theater ended: sign-out, new password, lock,
-- changed permissions (3.117.2). app_sessions is shared, and a linked app that
-- saves such a session a moment later can put the row back. App schema on
-- purpose: linked apps have no rights here. Trimmed after 90 days.
CREATE TABLE IF NOT EXISTS ended_sessions (
    sid_hash TEXT PRIMARY KEY,
    ended_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ── Prism FM integration (SANDBOXED — see prism_module.py) ────────────────────
-- Staging area for events pulled from Prism, the building's scheduling system.
-- The main app never reads these tables — prism_module only writes to
-- shows/show_performances/advance_data on an explicit admin import.

CREATE TABLE IF NOT EXISTS prism_events (
    id SERIAL PRIMARY KEY,
    prism_event_id INTEGER UNIQUE NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    event_status TEXT DEFAULT '',
    event_status_code TEXT DEFAULT '',
    first_date DATE DEFAULT NULL,
    last_date DATE DEFAULT NULL,
    venue_name TEXT DEFAULT '',
    stage_names TEXT DEFAULT '',
    tour_name TEXT DEFAULT '',
    number_of_shows INTEGER DEFAULT 0,
    is_rental INTEGER DEFAULT 0,
    dates_json TEXT DEFAULT '[]',
    raw_json TEXT DEFAULT '{}',
    content_hash TEXT DEFAULT '',
    prism_last_updated TEXT DEFAULT '',
    import_state TEXT DEFAULT 'new',
    imported_show_id INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    imported_at TIMESTAMP DEFAULT NULL,
    imported_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_prism_events_state ON prism_events(import_state, first_date);

CREATE TABLE IF NOT EXISTS prism_sync_log (
    id SERIAL PRIMARY KEY,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP DEFAULT NULL,
    trigger_type TEXT DEFAULT 'manual',
    triggered_by TEXT DEFAULT '',
    window_start DATE DEFAULT NULL,
    window_end DATE DEFAULT NULL,
    status TEXT DEFAULT 'running',
    events_fetched INTEGER DEFAULT 0,
    events_new INTEGER DEFAULT 0,
    events_updated INTEGER DEFAULT 0,
    events_unchanged INTEGER DEFAULT 0,
    error_text TEXT DEFAULT '',
    debug_log TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_prism_sync_log_started ON prism_sync_log(started_at);

-- Venue and stage catalog as reported by Prism's venues API — refreshed on
-- every sync so the /prism page can document what exists and drive the
-- per-venue visibility filter (prism_hidden_stages in app_settings).

CREATE TABLE IF NOT EXISTS prism_venues (
    id SERIAL PRIMARY KEY,
    prism_venue_id INTEGER UNIQUE NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    city TEXT DEFAULT '',
    state TEXT DEFAULT '',
    capacity INTEGER DEFAULT NULL,
    is_active INTEGER DEFAULT 1,
    stages_json TEXT DEFAULT '[]',
    raw_json TEXT DEFAULT '{}',
    first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Per-page daily performance rollups (admin /admin/performance page).
-- One row per (stat_date, endpoint) -- the in-app collector merges its
-- buffered counters in with an additive upsert, so multiple Gunicorn
-- workers on multiple servers can all flush the same row safely. All
-- timings are wall-clock milliseconds. The slow_* columns describe the
-- single slowest database query seen on that page that day.

CREATE TABLE IF NOT EXISTS perf_page_stats (
    id SERIAL PRIMARY KEY,
    stat_date DATE NOT NULL,
    endpoint TEXT NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 0,
    total_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    min_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    max_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_query_count INTEGER NOT NULL DEFAULT 0,
    db_max_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    slow_sql TEXT DEFAULT '',
    slow_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    slow_path TEXT DEFAULT '',
    slow_at TIMESTAMP DEFAULT NULL,
    UNIQUE(stat_date, endpoint)
);

-- Individual slow-query log -- one row per query that ran at or above the
-- perf_slow_query_ms app setting (default 100 ms). Trimmed to 90 days by
-- run_hourly_maintenance().

CREATE TABLE IF NOT EXISTS perf_slow_queries (
    id SERIAL PRIMARY KEY,
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    endpoint TEXT DEFAULT '',
    path TEXT DEFAULT '',
    duration_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    sql_text TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_perf_slow_queries_at ON perf_slow_queries(occurred_at);

-- Hourly rollups (3.14.0): same additive upsert as perf_page_stats, keyed by
-- hour too, so one day can be viewed hour by hour / narrowed to a time
-- window. Kept 90 days.
CREATE TABLE IF NOT EXISTS perf_hourly_stats (
    id SERIAL PRIMARY KEY,
    stat_date DATE NOT NULL,
    stat_hour INTEGER NOT NULL,
    endpoint TEXT NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 0,
    total_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    min_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    max_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_query_count INTEGER NOT NULL DEFAULT 0,
    db_max_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    UNIQUE(stat_date, stat_hour, endpoint)
);

-- Live request feed (3.14.0): individual requests, captured ONLY while an
-- admin has Settings -> Performance -> Live open (app_setting
-- perf_live_until, Python-clock epoch seconds). Kept 2 days.
CREATE TABLE IF NOT EXISTS perf_request_log (
    id BIGSERIAL PRIMARY KEY,
    occurred_at TIMESTAMP NOT NULL,
    endpoint TEXT DEFAULT '',
    method TEXT DEFAULT '',
    path TEXT DEFAULT '',
    status INTEGER DEFAULT 0,
    total_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    db_queries INTEGER NOT NULL DEFAULT 0,
    username TEXT DEFAULT '',
    worker TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_perf_request_log_at ON perf_request_log(occurred_at);

-- File storage migration runs (file_store.py, 3.1.0) -- one row per
-- S3 <-> PostgreSQL copy / verify run started from Settings -> System ->
-- Database -> File Redundancy. Progress lives here (not in worker memory) so
-- any worker or instance can report it. Copy-only: a run never deletes the
-- source copy.

CREATE TABLE IF NOT EXISTS file_migration_runs (
    id SERIAL PRIMARY KEY,
    direction TEXT NOT NULL,
    kinds TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'running',
    started_by INTEGER,
    started_by_name TEXT DEFAULT '',
    instance TEXT DEFAULT '',
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP DEFAULT NULL,
    total INTEGER DEFAULT 0,
    processed INTEGER DEFAULT 0,
    copied INTEGER DEFAULT 0,
    skipped INTEGER DEFAULT 0,
    verified INTEGER DEFAULT 0,
    mismatched INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    bytes_copied BIGINT DEFAULT 0,
    current_item TEXT DEFAULT '',
    cancel_requested INTEGER DEFAULT 0,
    per_kind_json TEXT DEFAULT '{}',
    errors_json TEXT DEFAULT '[]',
    message TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_file_migration_runs_started ON file_migration_runs(started_at);

-- Projects (3.49.0, projects_module.py + projects_docs_module.py): an
-- optional, default-OFF module. Every table is pm_* ("project" already means
-- Overhead & Project Crew: overhead_projects). PRIVATE: a project is readable
-- only by its pm_members rows (plus, since 3.75.0, every admin who is not a
-- document viewer, as role 'support' while the module is on: no expiry, no
-- activity row of its own), so none of these tables
-- may ever be listed in find_module, the audit log, the File Manager or
-- snapshot inspection (snapshot_module.PRIVATE_TABLES + RESTORE_BLOCKED).
-- Conventions: member / access rows die with the user (CASCADE), authorship
-- columns are SET NULL with a *_name snapshot stamped at write time (history
-- outlives accounts), timestamps are the DB clock, money DOUBLE PRECISION,
-- booleans INTEGER 0/1. Every child table carries project_id so each read
-- can be written "WHERE id = .. AND project_id = .." (never by id alone).

-- Who may use the module at all (granted on /settings/projects). An
-- app-schema table on purpose: the shared users table is read by other apps.
CREATE TABLE IF NOT EXISTS pm_access (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    granted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    granted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- rev is bumped by every write to the project or anything in it. Open pages
-- poll it and refetch on change.
CREATE TABLE IF NOT EXISTS pm_projects (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL,
    description         TEXT DEFAULT '',
    status              TEXT NOT NULL DEFAULT 'active',
    color               TEXT DEFAULT '',
    start_date          DATE,
    end_date            DATE,
    budget_visibility   TEXT NOT NULL DEFAULT 'members',
    viewers_can_comment INTEGER DEFAULT 1,
    summary_text        TEXT DEFAULT '',
    risks_text          TEXT DEFAULT '',
    rev                 INTEGER NOT NULL DEFAULT 0,
    created_by          INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- The overall budget limit (3.76.0). NULL = not set yet.
    budget_total        DOUBLE PRECISION
);

-- role: owner | editor | viewer. At most ONE owner per project, enforced by
-- the partial unique index (an ownership transfer demotes first, then
-- promotes, in one transaction).
CREATE TABLE IF NOT EXISTS pm_members (
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role       TEXT NOT NULL DEFAULT 'viewer',
    added_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    added_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (project_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_pm_members_user ON pm_members(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_members_one_owner ON pm_members(project_id) WHERE role = 'owner';

-- A project's own address book. source_contact_id remembers which row of the
-- app's contacts list it was copied from (no FK: a copy, never a live link).
CREATE TABLE IF NOT EXISTS pm_contacts (
    id                SERIAL PRIMARY KEY,
    project_id        INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    name              TEXT NOT NULL,
    company           TEXT DEFAULT '',
    role              TEXT DEFAULT '',
    email             TEXT DEFAULT '',
    phone             TEXT DEFAULT '',
    notes             TEXT DEFAULT '',
    source_contact_id INTEGER,
    created_by        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at        TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_contacts_project ON pm_contacts(project_id);

-- Meetings (3.75.0, projects_meetings_module.py): their OWN entity, like
-- markers - never read by dependencies, conflicts, shift plans, alerts or
-- task counts. Defined HERE, before pm_tasks and pm_notes, on purpose: both
-- of those carry meeting_id REFERENCES pm_meetings, and keeping the FK
-- target earlier in the file means a fresh install creates every FK inline
-- in one pass (no reliance on the retry passes of _apply_pg_schema) while an
-- upgraded database gets the same constraint, same default name, from the
-- ADD COLUMN .. REFERENCES line in _apply_column_migrations - so the two
-- stay column-for-column and constraint-for-constraint identical.
-- A series is the TEMPLATE of a recurring meeting. Its occurrences are
-- materialized pm_meetings rows (series_id). freq: weekly | biweekly |
-- monthly (the same Nth weekday as start_date). until_date is inclusive,
-- NULL = use occurrences (1..104). Times are 'HH:MM' or ''.
-- agenda_groups = JSON list of task group names (standing agenda groups),
-- attendee_json = JSON object with users and contacts id lists.
CREATE TABLE IF NOT EXISTS pm_meeting_series (
    id            SERIAL PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL DEFAULT '',
    freq          TEXT NOT NULL DEFAULT 'weekly',
    start_date    DATE NOT NULL,
    until_date    DATE,
    occurrences   INTEGER,
    start_time    TEXT DEFAULT '',
    end_time      TEXT DEFAULT '',
    location      TEXT DEFAULT '',
    show_id       INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    agenda_groups TEXT DEFAULT '[]',
    attendee_json TEXT DEFAULT '{}',
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- Teams / online meeting invite text as pasted from Outlook (3.76.0),
    -- copied to occurrences like location.
    online_info   TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_pm_meeting_series_project ON pm_meeting_series(project_id);

-- One meeting. detached = 1: edited on its own, so "this and following"
-- series edits leave it alone. status: scheduled | held | cancelled.
-- ai_* hold the optional AI action-item suggestions (ai_job_id is a bare
-- INTEGER: ai_jobs rows are transient and trimmed, the suggestions live
-- here, and ai_notes_rev is the note rev they were made from).
CREATE TABLE IF NOT EXISTS pm_meetings (
    id            SERIAL PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    series_id     INTEGER REFERENCES pm_meeting_series(id) ON DELETE SET NULL,
    detached      INTEGER DEFAULT 0,
    title         TEXT NOT NULL DEFAULT '',
    meeting_date  DATE NOT NULL,
    start_time    TEXT DEFAULT '',
    end_time      TEXT DEFAULT '',
    location      TEXT DEFAULT '',
    show_id       INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    status        TEXT NOT NULL DEFAULT 'scheduled',
    agenda_groups TEXT DEFAULT '[]',
    held_at       TIMESTAMP,
    held_by       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    ai_job_id     INTEGER,
    ai_items_json TEXT DEFAULT '',
    ai_at         TIMESTAMP,
    ai_notes_rev  INTEGER,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_name  TEXT DEFAULT '',
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- Teams / online meeting invite text as pasted from Outlook (3.76.0).
    -- location stays the room.
    online_info   TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_pm_meetings_project ON pm_meetings(project_id, meeting_date);
CREATE INDEX IF NOT EXISTS idx_pm_meetings_series ON pm_meetings(series_id);

-- Who is invited: a project member (user_id) OR a project contact
-- (contact_id), one per row. Rows die with the user / contact.
CREATE TABLE IF NOT EXISTS pm_meeting_attendees (
    id         SERIAL PRIMARY KEY,
    meeting_id INTEGER NOT NULL REFERENCES pm_meetings(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE CASCADE,
    contact_id INTEGER REFERENCES pm_contacts(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_meeting_att_user ON pm_meeting_attendees(meeting_id, user_id) WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_meeting_att_contact ON pm_meeting_attendees(meeting_id, contact_id) WHERE contact_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_pm_meeting_att_user2 ON pm_meeting_attendees(user_id);

-- status: todo | doing | blocked | done. priority: 0 low .. 3 urgent.
-- Deleting is soft (deleted_at). updated_* move only for writes to the
-- task's own columns or its dependencies, never for comments or reorder.
CREATE TABLE IF NOT EXISTS pm_tasks (
    id           SERIAL PRIMARY KEY,
    project_id   INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    title        TEXT NOT NULL,
    description  TEXT DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'todo',
    priority     INTEGER NOT NULL DEFAULT 1,
    assignee_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    group_name   TEXT DEFAULT '',
    start_date   DATE,
    due_date     DATE,
    is_milestone INTEGER DEFAULT 0,
    -- A key moment INSIDE start_date..due_date, drawn as a diamond on the bar
    -- (3.64.0). Independent of is_milestone, which means the whole task IS
    -- the key date and has no span to mark.
    milestone_date DATE,
    sort_order   INTEGER DEFAULT 0,
    show_id      INTEGER REFERENCES shows(id) ON DELETE SET NULL,
    contact_id   INTEGER REFERENCES pm_contacts(id) ON DELETE SET NULL,
    completed_at TIMESTAMP,
    completed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_name TEXT DEFAULT '',
    deleted_at   TIMESTAMP,
    deleted_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    deleted_name TEXT DEFAULT '',
    -- The meeting this task came from = an ACTION ITEM (3.75.0). Its index
    -- is in _apply_column_migrations (an index on a migrated column).
    meeting_id   INTEGER REFERENCES pm_meetings(id) ON DELETE SET NULL,
    -- A DELIVERABLE task (3.78.0): it can't be set Done until a live file
    -- with a version is attached to it (pm_files.task_id).
    requires_file INTEGER DEFAULT 0,
    -- 'task' | 'schedule' | 'advance' (3.79.0): a show task — its show_id's
    -- Production Schedule / Advance is edited inside the task.
    kind TEXT DEFAULT 'task'
);
CREATE INDEX IF NOT EXISTS idx_pm_tasks_project ON pm_tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_pm_tasks_assignee ON pm_tasks(assignee_id);
CREATE INDEX IF NOT EXISTS idx_pm_tasks_show ON pm_tasks(show_id);

-- task_id depends on depends_on_id (finish-to-start). Both tasks are always
-- in the same project (checked on write).
-- overlap_days (3.67.0): an ACCEPTED overlap. The dependent may begin up to
-- this many days earlier than the rule allows (an install's last day shared
-- with the training that needs it) without being a conflict; overlap_note
-- is the person's justification, overlap_by / overlap_name / overlap_at who
-- accepted it and when. 0 = the plain rule. An overlap that grows past the
-- accepted days is a conflict again.
CREATE TABLE IF NOT EXISTS pm_task_deps (
    task_id       INTEGER NOT NULL REFERENCES pm_tasks(id) ON DELETE CASCADE,
    depends_on_id INTEGER NOT NULL REFERENCES pm_tasks(id) ON DELETE CASCADE,
    overlap_days  INTEGER NOT NULL DEFAULT 0,
    overlap_note  TEXT DEFAULT '',
    overlap_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    overlap_name  TEXT DEFAULT '',
    overlap_at    TIMESTAMP,
    PRIMARY KEY (task_id, depends_on_id)
);
CREATE INDEX IF NOT EXISTS idx_pm_task_deps_depends ON pm_task_deps(depends_on_id);

-- The people a task is assigned to (3.67.0 - was the single
-- pm_tasks.assignee_id, which is still kept = the first of these for older
-- readers). position = the order they were added. Rows die with the task,
-- the project or the account; a member who LEAVES keeps their rows (the page
-- says "(not on project)"), as the single assignee did.
CREATE TABLE IF NOT EXISTS pm_task_assignees (
    task_id    INTEGER NOT NULL REFERENCES pm_tasks(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (task_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_pm_task_assignees_user ON pm_task_assignees(user_id);
CREATE INDEX IF NOT EXISTS idx_pm_task_assignees_project ON pm_task_assignees(project_id);

-- Teams (3.67.0): a named set of a project's members, so several people can
-- be put on a task at once. A shortcut only: assigning a team adds its
-- members as individual assignees (pm_task_assignees); changing the team
-- later does not touch tasks already assigned. Members only — someone
-- removed from the project leaves its teams.
CREATE TABLE IF NOT EXISTS pm_teams (
    id         SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_teams_project ON pm_teams(project_id);

CREATE TABLE IF NOT EXISTS pm_team_members (
    team_id    INTEGER NOT NULL REFERENCES pm_teams(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (team_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_pm_team_members_user ON pm_team_members(user_id);

-- One row per due / overdue alert already sent (kind + ref = the due date,
-- '<date>:<user id>' per recipient since 3.68.1
-- it was sent for). The hourly job claims with INSERT .. ON CONFLICT DO
-- NOTHING RETURNING, so several workers can never send the same alert twice.
CREATE TABLE IF NOT EXISTS pm_task_alerts (
    task_id    INTEGER NOT NULL REFERENCES pm_tasks(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    ref        TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (task_id, kind, ref)
);

-- task_id AND file_id both NULL = the project's discussion. Comments outlive
-- their author (SET NULL + author_name), as show comments do.
-- file_id is a plain INTEGER, not an FK: pm_files is created LATER in this
-- script and a forward reference fails on PostgreSQL (the same reason
-- overhead_labor_requests.template_id is bare). It also keeps a fresh
-- install and an upgraded database column-for-column identical, since the
-- migration below can only add a plain column. pm_file_purge therefore
-- deletes a file's comments itself - which is what we want anyway: purging
-- destroys the bytes, and SET NULL would be actively wrong, because 'no
-- task, no file' is how a project-level discussion post is recognised.
CREATE TABLE IF NOT EXISTS pm_comments (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    task_id     INTEGER REFERENCES pm_tasks(id) ON DELETE CASCADE,
    file_id     INTEGER,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    author_name TEXT DEFAULT '',
    body        TEXT NOT NULL,
    edited_at   TIMESTAMP,
    deleted_at  TIMESTAMP,
    deleted_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_comments_project ON pm_comments(project_id);
CREATE INDEX IF NOT EXISTS idx_pm_comments_task ON pm_comments(task_id);

-- A task group's colour on the Timeline, and ONLY when someone overrode it:
-- groups are free text on pm_tasks.group_name, so a group with no row here
-- still gets its stable auto-colour from the palette. No row = no opinion.
CREATE TABLE IF NOT EXISTS pm_task_groups (
    id         SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    color      TEXT DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_task_groups_name ON pm_task_groups(project_id, name);

-- The project's own history (the app's audit_log is admin-readable, so
-- project writes never go there). detail is a server-built sentence
-- fragment that may hold titles but NEVER an amount. Entities budget_line /
-- budget_source are hidden from members who may not see the budget.
CREATE TABLE IF NOT EXISTS pm_activity (
    id         SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT DEFAULT '',
    verb       TEXT NOT NULL,
    entity     TEXT NOT NULL DEFAULT '',
    entity_id  INTEGER,
    detail     TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_activity_project ON pm_activity(project_id);

-- Shows linked to a project. Unlinking deletes only this row, never the show.
CREATE TABLE IF NOT EXISTS pm_shows (
    id         SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    show_id    INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    linked_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    linked_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (project_id, show_id)
);
CREATE INDEX IF NOT EXISTS idx_pm_shows_show ON pm_shows(show_id);

-- A file = a title + its versions. current_version_id is the newest REAL
-- version (set in the transaction that inserts it. no FK: the two tables
-- point at each other). budget_only 1 = exists only for members who may see
-- the budget. Archive stamps deleted_at here AND on every version row.
CREATE TABLE IF NOT EXISTS pm_files (
    id                 SERIAL PRIMARY KEY,
    project_id         INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    title              TEXT NOT NULL DEFAULT '',
    folder             TEXT DEFAULT '',
    current_version_id INTEGER,
    budget_only        INTEGER DEFAULT 0,
    created_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at         TIMESTAMP,
    deleted_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    -- The task this file was delivered on (3.78.0). Its index is in
    -- _apply_column_migrations (an index on a migrated column).
    task_id            INTEGER REFERENCES pm_tasks(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_pm_files_project ON pm_files(project_id);

-- The file_store kind 'module_files' (file_data / s3_key / content_sha256
-- of the UNCOMPRESSED bytes). Real versions: version >= 1 and preview_of
-- NULL. A cached PDF preview of an office document is a row with preview_of
-- = the source version id and version = -(source version number), at most
-- one per source (the partial unique index), so every query that lists,
-- counts, numbers, searches or extracts versions adds "preview_of IS NULL".
-- kind: pdf | image | office | email | text | other. extract_status: ''
-- (pending) then done | none | error.
CREATE TABLE IF NOT EXISTS pm_file_versions (
    id             SERIAL PRIMARY KEY,
    file_id        INTEGER NOT NULL REFERENCES pm_files(id) ON DELETE CASCADE,
    project_id     INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    version        INTEGER NOT NULL,
    filename       TEXT NOT NULL,
    mime_type      TEXT DEFAULT 'application/octet-stream',
    kind           TEXT NOT NULL DEFAULT 'other',
    file_size      INTEGER DEFAULT 0,
    file_data      BYTEA,
    s3_key         TEXT,
    is_compressed  INTEGER DEFAULT 0,
    content_sha256 TEXT,
    extracted_text TEXT,
    extract_status TEXT NOT NULL DEFAULT '',
    email_json     TEXT,
    preview_of     INTEGER,
    uploaded_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    uploader_name  TEXT DEFAULT '',
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at     TIMESTAMP,
    UNIQUE (file_id, version)
);
CREATE INDEX IF NOT EXISTS idx_pm_file_versions_project ON pm_file_versions(project_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_file_versions_preview ON pm_file_versions(preview_of) WHERE preview_of IS NOT NULL;

-- Budget lines. The three amounts are NULL when not entered (never 0 by
-- default: "no estimate yet" is not "estimated at nothing").
CREATE TABLE IF NOT EXISTS pm_budget_lines (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    category    TEXT DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    estimate    DOUBLE PRECISION,
    committed   DOUBLE PRECISION,
    actual      DOUBLE PRECISION,
    contact_id  INTEGER REFERENCES pm_contacts(id) ON DELETE SET NULL,
    task_id     INTEGER REFERENCES pm_tasks(id) ON DELETE SET NULL,
    notes       TEXT DEFAULT '',
    sort_order  INTEGER DEFAULT 0,
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at  TIMESTAMP,
    -- 1 = the estimate is the line's worksheet total (3.76.0), kept in step
    -- by the worksheet save and read-only in the line editor.
    estimate_from_worksheet INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_pm_budget_lines_project ON pm_budget_lines(project_id);

-- A line's worksheet (3.76.0): the sub-calculation behind its estimate.
-- Row amount = qty x units x rate (blank qty / units count as 1, a blank
-- rate leaves the row without an amount). position_id is a plain INTEGER
-- (job_positions, display only - the rate is copied into the row).
CREATE TABLE IF NOT EXISTS pm_budget_worksheet_rows (
    id          SERIAL PRIMARY KEY,
    line_id     INTEGER NOT NULL REFERENCES pm_budget_lines(id) ON DELETE CASCADE,
    project_id  INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    sort_order  INTEGER DEFAULT 0,
    label       TEXT DEFAULT '',
    qty         DOUBLE PRECISION,
    units       DOUBLE PRECISION,
    unit_label  TEXT DEFAULT '',
    rate        DOUBLE PRECISION,
    note        TEXT DEFAULT '',
    position_id INTEGER,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_budget_ws_line ON pm_budget_worksheet_rows(line_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_pm_budget_ws_project ON pm_budget_worksheet_rows(project_id);

-- Budget categories with an optional budget limit (3.76.0). A row exists
-- independently of lines (budget a category before any line). Lines keep
-- their free-text category and match a row case-insensitively + trimmed,
-- hence the unique index on lower(name).
CREATE TABLE IF NOT EXISTS pm_budget_categories (
    id            SERIAL PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    budget_amount DOUBLE PRECISION,
    sort_order    INTEGER DEFAULT 0,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_budget_categories_name ON pm_budget_categories(project_id, lower(name));

-- Every change of a budget limit (3.76.0). category '' = the overall total.
-- Amounts live HERE only, never in pm_activity or syslog.
CREATE TABLE IF NOT EXISTS pm_budget_limit_history (
    id         SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    category   TEXT DEFAULT '',
    old_value  DOUBLE PRECISION,
    new_value  DOUBLE PRECISION,
    note       TEXT DEFAULT '',
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_budget_limit_history_project ON pm_budget_limit_history(project_id, created_at);

-- One row per changed field of a budget line (old / new as text, plus the
-- optional "why" note of that save).
CREATE TABLE IF NOT EXISTS pm_budget_history (
    id         SERIAL PRIMARY KEY,
    line_id    INTEGER NOT NULL REFERENCES pm_budget_lines(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT DEFAULT '',
    field      TEXT NOT NULL,
    old_value  TEXT,
    new_value  TEXT,
    note       TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_budget_history_project ON pm_budget_history(project_id);
CREATE INDEX IF NOT EXISTS idx_pm_budget_history_line ON pm_budget_history(line_id);

-- Where a budget figure came from. kind: file (file_id + the version it was
-- pinned to) | note (label + body) | link (label + url).
CREATE TABLE IF NOT EXISTS pm_budget_sources (
    id           SERIAL PRIMARY KEY,
    line_id      INTEGER NOT NULL REFERENCES pm_budget_lines(id) ON DELETE CASCADE,
    project_id   INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    kind         TEXT NOT NULL,
    file_id      INTEGER REFERENCES pm_files(id) ON DELETE SET NULL,
    version_id   INTEGER,
    label        TEXT DEFAULT '',
    body         TEXT DEFAULT '',
    url          TEXT DEFAULT '',
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    creator_name TEXT DEFAULT '',
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_budget_sources_project ON pm_budget_sources(project_id);
CREATE INDEX IF NOT EXISTS idx_pm_budget_sources_line ON pm_budget_sources(line_id);
CREATE INDEX IF NOT EXISTS idx_pm_budget_sources_file ON pm_budget_sources(file_id);

-- Notes: body_html is sanitized on the way in, body_text is its plain text
-- (search). rev is the note's own save counter (a save names the rev it was
-- based on and is refused when someone saved in between).
CREATE TABLE IF NOT EXISTS pm_notes (
    id           SERIAL PRIMARY KEY,
    project_id   INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    title        TEXT NOT NULL DEFAULT 'Untitled',
    body_html    TEXT DEFAULT '',
    body_text    TEXT DEFAULT '',
    rev          INTEGER NOT NULL DEFAULT 1,
    updated_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_name TEXT DEFAULT '',
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at   TIMESTAMP,
    -- Set = this is a meeting's notes (3.75.0, at most one note per meeting:
    -- partial unique idx_pm_notes_meeting, created in
    -- _apply_column_migrations after the column exists on an upgrade).
    meeting_id   INTEGER REFERENCES pm_meetings(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_pm_notes_project ON pm_notes(project_id);

CREATE TABLE IF NOT EXISTS pm_note_versions (
    id         SERIAL PRIMARY KEY,
    note_id    INTEGER NOT NULL REFERENCES pm_notes(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    title      TEXT,
    body_html  TEXT,
    saved_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    saver_name TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_note_versions_project ON pm_note_versions(project_id);
CREATE INDEX IF NOT EXISTS idx_pm_note_versions_note ON pm_note_versions(note_id);

-- Timeline markers: a dated note that is not a task (a holiday, a building
-- closure). end_date NULL = one day, else an inclusive span. Markers never
-- take part in dependencies, conflicts, shift plans, alerts or task counts.
-- Delete is a hard delete (the project history keeps the activity row).
CREATE TABLE IF NOT EXISTS pm_markers (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    marker_date DATE NOT NULL,
    end_date    DATE,
    label       TEXT NOT NULL DEFAULT '',
    color       TEXT DEFAULT '',
    notes       TEXT DEFAULT '',
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_markers_project ON pm_markers(project_id);

-- A meeting's agenda (3.75.0; pm_meetings itself is defined before
-- pm_tasks, see there). task_id NULL = a free-text item, else text is the
-- task title snapshot. notes = a short discussion note for the item.
-- snapshot_json is written when the meeting is marked held (the task's
-- status / due / assignees at that moment, shown beside the live state).
CREATE TABLE IF NOT EXISTS pm_meeting_agenda (
    id            SERIAL PRIMARY KEY,
    meeting_id    INTEGER NOT NULL REFERENCES pm_meetings(id) ON DELETE CASCADE,
    project_id    INTEGER NOT NULL REFERENCES pm_projects(id) ON DELETE CASCADE,
    sort_order    INTEGER DEFAULT 0,
    task_id       INTEGER REFERENCES pm_tasks(id) ON DELETE SET NULL,
    text          TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    snapshot_json TEXT DEFAULT '',
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pm_meeting_agenda_meeting ON pm_meeting_agenda(meeting_id);

-- ── Show estimates (3.92.0, estimates_module.py) ──────────────────────────
-- Templates: an EXTERNAL LABOR item (3.102.0) is a vendor, ONE flat fee
-- (NULL = not set, typed when it is added) and a note that says what it
-- contains. It has no link to job positions or pay rates. Adding one COPIES
-- it into an estimate line, so editing or deleting it never changes an
-- estimate. default_hours / default_days are legacy (nothing reads them).
CREATE TABLE IF NOT EXISTS estimate_labor_blocks (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    vendor        TEXT DEFAULT '',
    flat_fee      DOUBLE PRECISION,
    notes         TEXT DEFAULT '',
    default_hours DOUBLE PRECISION DEFAULT 10,
    default_days  INTEGER DEFAULT 1,
    sort_order    INTEGER DEFAULT 0,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- One estimate per show. status draft | locked (locked when the show goes
-- live: its numbers stay as quoted, locked_total = the total then).
-- rev = optimistic-concurrency counter, bumped by every write.
CREATE TABLE IF NOT EXISTS show_estimates (
    id                SERIAL PRIMARY KEY,
    show_id           INTEGER NOT NULL UNIQUE REFERENCES shows(id) ON DELETE CASCADE,
    status            TEXT NOT NULL DEFAULT 'draft',
    days              INTEGER DEFAULT 1,
    contingency_pct   DOUBLE PRECISION DEFAULT 0,
    notes             TEXT DEFAULT '',
    basis_description TEXT DEFAULT '',
    rev               INTEGER DEFAULT 0,
    locked_at         TIMESTAMP,
    locked_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    locked_total      DOUBLE PRECISION,
    rentals_copied_at TIMESTAMP,
    gear_copied_at TIMESTAMP,
    created_by        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- An estimate's lines. kind labor | gear | rental | other. Every number is
-- the line's own copy (position_id / asset_type_id / source_id are plain
-- references, no FK: a line outlives its template / catalog item).
-- amount is computed by the server (estimates_module.line_amount).
CREATE TABLE IF NOT EXISTS show_estimate_lines (
    id            SERIAL PRIMARY KEY,
    show_id       INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    estimate_id   INTEGER NOT NULL REFERENCES show_estimates(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL DEFAULT 'other',
    section       TEXT DEFAULT '',
    label         TEXT DEFAULT '',
    position_id   INTEGER,
    asset_type_id INTEGER,
    source_id     INTEGER,
    vendor        TEXT DEFAULT '',
    quantity      INTEGER DEFAULT 1,
    hours         DOUBLE PRECISION,
    days          INTEGER DEFAULT 1,
    rate          DOUBLE PRECISION DEFAULT 0,
    weekly_rate   DOUBLE PRECISION,
    rate_basis    TEXT DEFAULT 'flat',
    amount        DOUBLE PRECISION DEFAULT 0,
    note          TEXT DEFAULT '',
    sort_order    INTEGER DEFAULT 0,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source_ref    TEXT DEFAULT ''
);
-- What an estimate was built from (3.95.0): the show's tech rider (and its
-- revisions). Removing one ARCHIVES it (deleted_at / deleted_by, DB bytes
-- gzipped in place, S3 object kept), never destroys it: these say what the
-- estimate was built against. Keyed by show (the estimate is one per show).
-- Bytes are file_store kind estimate_files.
CREATE TABLE IF NOT EXISTS estimate_documents (
    id             SERIAL PRIMARY KEY,
    show_id        INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    file_name      TEXT DEFAULT '',
    mime_type      TEXT DEFAULT '',
    file_size      INTEGER DEFAULT 0,
    file_data      BYTEA,
    s3_key         TEXT DEFAULT NULL,
    content_sha256 TEXT DEFAULT NULL,
    is_compressed  INTEGER NOT NULL DEFAULT 0,
    uploaded_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    uploaded_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at     TIMESTAMP DEFAULT NULL,
    deleted_by     INTEGER REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_estimate_documents_show ON estimate_documents(show_id);

CREATE INDEX IF NOT EXISTS idx_show_estimate_lines_show ON show_estimate_lines(show_id);
CREATE INDEX IF NOT EXISTS idx_show_estimate_lines_estimate ON show_estimate_lines(estimate_id);

-- A show's production budget (estimates_module). One per show. Each part
-- (labor / gear / rental / other) NULL = no budget for that part. The
-- overall budget = total when set, else the sum of the parts that are set.
-- source manual (typed) | estimate (copied from the show estimate).
-- rev = optimistic-concurrency counter, bumped by every write.
CREATE TABLE IF NOT EXISTS show_budgets (
    id          SERIAL PRIMARY KEY,
    show_id     INTEGER NOT NULL UNIQUE REFERENCES shows(id) ON DELETE CASCADE,
    total       DOUBLE PRECISION,
    labor       DOUBLE PRECISION,
    gear        DOUBLE PRECISION,
    rental      DOUBLE PRECISION,
    other       DOUBLE PRECISION,
    notes       TEXT DEFAULT '',
    source      TEXT DEFAULT 'manual',
    rev         INTEGER DEFAULT 0,
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


# Tables that belong in the shared schema (user/auth — reusable across apps).
# Only tables whose FK references stay within the shared schema belong here.
# Tables like active_sessions and audit_log reference shows (app schema)
# so they must live in the app schema.
SHARED_TABLES = {
    'users', 'app_settings',
    'password_reset_tokens', 'user_pending_registration',
    'site_messages', 'site_message_dismissals', 'site_message_views',
    # Server-side session store — shared so multiple apps can read the
    # same login state when pointed at the same PostgreSQL DB.
    'app_sessions',
    # The other apps on this user directory and who may use each one.
    'app_registry', 'app_access',
}

def _table_for_stmt(stmt):
    """Return the table name referenced by a CREATE TABLE or CREATE INDEX statement.

    Uses _MK_TABLE_RE / _MK_INDEX_RE (defined below; read at call time)."""
    m = _MK_TABLE_RE.search(stmt)
    if m:
        return m.group(2)
    m = _MK_INDEX_RE.search(stmt)
    if m:
        return m.group(3)
    return None


# Startup migrations run in EVERY gunicorn worker on EVERY start. Two rules
# keep that from hurting live traffic (both learned the hard way, 3.0.1):
#   * They're serialized across workers/servers by a PostgreSQL advisory
#     lock, so 4 workers never migrate concurrently.
#   * Statements already reflected in the catalog are SKIPPED. PostgreSQL
#     takes the table lock BEFORE honouring IF NOT EXISTS (AccessExclusive
#     for ALTER TABLE, Share for CREATE INDEX), so a "no-op" migration batch
#     used to lock ~40 hot tables — including the cross-app shared.users —
#     and deadlocked request transactions (DeadlockDetected 500s on restart).
_MIGRATE_LOCK_KEY = 321_000_001

_ADD_COL_RE = re.compile(r'ALTER\s+TABLE\s+"?(\w+)"?\.(\w+)\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)', re.I)
_DROP_NN_RE = re.compile(r'ALTER\s+TABLE\s+"?(\w+)"?\.(\w+)\s+ALTER\s+COLUMN\s+(\w+)\s+DROP\s+NOT\s+NULL', re.I)
_MK_INDEX_RE = re.compile(r'CREATE\s+(?:UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+ON\s+(?:"?(\w+)"?\.)?(\w+)', re.I)
_MK_TABLE_RE = re.compile(r'CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+(?:"?(\w+)"?\.)?(\w+)', re.I)


def _catalog(cur, app_schema, shared_schema):
    """Snapshot of what already exists: tables, columns (+nullability), indexes."""
    sch = (app_schema, shared_schema)
    cur.execute("SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema IN (%s, %s)", sch)
    tables = {(a, b) for a, b in cur.fetchall()}
    cur.execute("SELECT table_schema, table_name, column_name, is_nullable "
                "FROM information_schema.columns WHERE table_schema IN (%s, %s)", sch)
    cols = {(a, b, c): n for a, b, c, n in cur.fetchall()}
    cur.execute("SELECT schemaname, indexname FROM pg_indexes WHERE schemaname IN (%s, %s)", sch)
    indexes = {(a, b) for a, b in cur.fetchall()}
    return {'tables': tables, 'cols': cols, 'indexes': indexes}


def _already_applied(stmt, cat, default_schema):
    """True when `stmt` is an idempotent DDL whose effect the catalog already
    shows, so executing it would only take locks. Unknown statements → False."""
    m = _ADD_COL_RE.search(stmt)
    if m:
        return (m.group(1), m.group(2), m.group(3)) in cat['cols']
    m = _DROP_NN_RE.search(stmt)
    if m:
        return cat['cols'].get((m.group(1), m.group(2), m.group(3))) == 'YES'
    m = _MK_INDEX_RE.search(stmt)
    if m:
        return ((m.group(2) or default_schema), m.group(1)) in cat['indexes']
    m = _MK_TABLE_RE.search(stmt)
    if m:
        return ((m.group(1) or default_schema), m.group(2)) in cat['tables']
    return False


def _apply_pg_schema(conn, app_schema, shared_schema):
    """
    Execute every PG_SCHEMA statement, committing after each success and
    retrying failures in later passes.

    Why: the statements are not strictly FK-ordered (e.g. form_sections
    references asset_categories, defined later), and a single-transaction
    pass can never converge — each failed statement rolls back every
    uncommitted CREATE before it, so on an EMPTY database a fresh init
    always died and migrate_db_postgres only ever managed to create the
    tail of the file. Per-statement commits make ordering irrelevant:
    anything whose FK target is missing simply succeeds on a later pass.

    Returns a list of (statement, error) still failing after all passes
    (empty on success).
    """
    cur = conn.cursor()
    # Drop full-line `--` comments BEFORE splitting on ';'. The splitter has
    # no real SQL parser, so a semicolon inside a comment used to cut the
    # NEXT statement's head off — 2.38.0's venue_colors comment did exactly
    # that ("...'#rrggbb'; empty = ..."), leaving venue_colors permanently
    # uncreated on PostgreSQL while SQLite (a real parser) sailed through.
    # PG_SCHEMA is pure DDL (no INSERTs), so line-level stripping is safe.
    sql_only = '\n'.join(
        line for line in PG_SCHEMA.splitlines()
        if not line.lstrip().startswith('--'))
    pending = [s.strip() for s in sql_only.split(';') if s.strip()]
    cat = _catalog(cur, app_schema, shared_schema)
    conn.commit()
    pending = [st for st in pending
               if not _already_applied(st, cat, shared_schema if _table_for_stmt(st) in SHARED_TABLES else app_schema)]
    failures = []
    for _pass in range(8):
        failures = []
        for stmt in pending:
            table = _table_for_stmt(stmt)
            if table and table in SHARED_TABLES:
                cur.execute(f'SET search_path TO "{shared_schema}"')
            else:
                cur.execute(f'SET search_path TO "{app_schema}", "{shared_schema}"')
            try:
                cur.execute(stmt)
                conn.commit()
            except Exception as e:
                conn.rollback()
                failures.append((stmt, e))
        if not failures:
            break
        pending = [s for s, _ in failures]
    cur.close()
    return failures




def _apply_column_migrations(cur, app_schema, shared_schema, cat=None, billable_is_new=None):
    """ALTER TABLE … ADD COLUMN IF NOT EXISTS (and friends) for columns added
    after a table first shipped. Fully idempotent. Returns the count applied."""
    app_alters = [
        # Who's Online activity state (3.88.0): typing / active / idle / away
        # + seconds since the last input — a state, never what was typed.
        f'ALTER TABLE "{app_schema}".active_sessions ADD COLUMN IF NOT EXISTS activity TEXT',
        f'ALTER TABLE "{app_schema}".active_sessions ADD COLUMN IF NOT EXISTS idle_secs INTEGER',
        # External-rental catalog in the Asset Manager (3.93.0): a category
        # flag + the priced vendor-item fields on its types.
        f'ALTER TABLE "{app_schema}".asset_categories ADD COLUMN IF NOT EXISTS is_external_rental INTEGER DEFAULT 0',
        # Estimate external labor (3.102.0): a vendor + a flat fee, no job
        # positions. flat_fee NULL = not set.
        f"ALTER TABLE \"{app_schema}\".estimate_labor_blocks ADD COLUMN IF NOT EXISTS vendor TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".estimate_labor_blocks ADD COLUMN IF NOT EXISTS flat_fee DOUBLE PRECISION',
        # The past-show item an estimate line was copied from.
        f"ALTER TABLE \"{app_schema}\".show_estimate_lines ADD COLUMN IF NOT EXISTS source_ref TEXT DEFAULT ''",
        # What an estimate was built from (3.95.0): the Programming
        # department's show description when there is no tech rider.
        f"ALTER TABLE \"{app_schema}\".show_estimates ADD COLUMN IF NOT EXISTS basis_description TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".show_estimates ADD COLUMN IF NOT EXISTS gear_copied_at TIMESTAMP",
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS ext_rate DOUBLE PRECISION DEFAULT 0',
        f"ALTER TABLE \"{app_schema}\".asset_types ADD COLUMN IF NOT EXISTS ext_rate_basis TEXT DEFAULT 'flat'",
        f"ALTER TABLE \"{app_schema}\".asset_types ADD COLUMN IF NOT EXISTS description TEXT DEFAULT ''",
        # Projects (3.64.0). pm_ tables shipped whole until now, so these are
        # the module's first column migrations; a 3.63.x database needs them.
        f'ALTER TABLE "{app_schema}".pm_comments ADD COLUMN IF NOT EXISTS file_id INTEGER',
        # Indexes on a MIGRATED column live here, after the ADD COLUMN, never in
        # PG_SCHEMA: PG_SCHEMA runs first, so on an upgraded database its
        # CREATE INDEX met a column that did not exist yet and printed
        # 'PostgreSQL init failed' on the first start after deploying 3.63.2.
        f'CREATE INDEX IF NOT EXISTS idx_pm_comments_file ON "{app_schema}".pm_comments(file_id)',
        f'ALTER TABLE "{app_schema}".pm_tasks ADD COLUMN IF NOT EXISTS milestone_date DATE',
        # Project crew via Overhead & Project Crew (3.66.0).
        f'ALTER TABLE "{app_schema}".overhead_projects ADD COLUMN IF NOT EXISTS pm_project_id INTEGER',
        f'CREATE UNIQUE INDEX IF NOT EXISTS idx_oh_projects_pm ON "{app_schema}".overhead_projects(pm_project_id) '
        f'WHERE pm_project_id IS NOT NULL',
        f'ALTER TABLE "{app_schema}".overhead_labor_groups ADD COLUMN IF NOT EXISTS pm_task_id INTEGER',
        f'CREATE INDEX IF NOT EXISTS idx_oh_groups_pm_task ON "{app_schema}".overhead_labor_groups(pm_task_id)',
        # Projects (3.67.0): an accepted overlap on a dependency.
        f'ALTER TABLE "{app_schema}".pm_task_deps ADD COLUMN IF NOT EXISTS overlap_days INTEGER NOT NULL DEFAULT 0',
        f"ALTER TABLE \"{app_schema}\".pm_task_deps ADD COLUMN IF NOT EXISTS overlap_note TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".pm_task_deps ADD COLUMN IF NOT EXISTS overlap_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f"ALTER TABLE \"{app_schema}\".pm_task_deps ADD COLUMN IF NOT EXISTS overlap_name TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".pm_task_deps ADD COLUMN IF NOT EXISTS overlap_at TIMESTAMP',
        # Projects (3.75.0): meetings. pm_meetings is created by PG_SCHEMA
        # (which runs first), so the FK target exists here. The REFERENCES
        # clause matches the inline one in PG_SCHEMA's CREATE TABLE, so the
        # constraint gets the same default name (pm_<t>_meeting_id_fkey) on
        # a fresh install and an upgrade. Once the column exists,
        # _already_applied skips the ALTER and the indexes, so later starts
        # take no lock on pm_tasks / pm_notes.
        f'ALTER TABLE "{app_schema}".pm_tasks ADD COLUMN IF NOT EXISTS meeting_id INTEGER '
        f'REFERENCES "{app_schema}".pm_meetings(id) ON DELETE SET NULL',
        f'CREATE INDEX IF NOT EXISTS idx_pm_tasks_meeting ON "{app_schema}".pm_tasks(meeting_id)',
        f'ALTER TABLE "{app_schema}".pm_notes ADD COLUMN IF NOT EXISTS meeting_id INTEGER '
        f'REFERENCES "{app_schema}".pm_meetings(id) ON DELETE SET NULL',
        f'CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_notes_meeting ON "{app_schema}".pm_notes(meeting_id) '
        f'WHERE meeting_id IS NOT NULL',
        # Projects (3.76.0): budget limits, line worksheets, Teams info.
        # The three new tables come whole from PG_SCHEMA; no index here is on
        # a migrated column.
        f'ALTER TABLE "{app_schema}".pm_projects ADD COLUMN IF NOT EXISTS budget_total DOUBLE PRECISION',
        f'ALTER TABLE "{app_schema}".pm_budget_lines ADD COLUMN IF NOT EXISTS estimate_from_worksheet INTEGER DEFAULT 0',
        f"ALTER TABLE \"{app_schema}\".pm_meetings ADD COLUMN IF NOT EXISTS online_info TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".pm_meeting_series ADD COLUMN IF NOT EXISTS online_info TEXT DEFAULT ''",
        # Projects (3.78.0): deliverable tasks — files attached to a task.
        f'ALTER TABLE "{app_schema}".pm_tasks ADD COLUMN IF NOT EXISTS requires_file INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".pm_files ADD COLUMN IF NOT EXISTS task_id INTEGER '
        f'REFERENCES "{app_schema}".pm_tasks(id) ON DELETE SET NULL',
        f'CREATE INDEX IF NOT EXISTS idx_pm_files_task ON "{app_schema}".pm_files(task_id)',
        # Tentative shows, follower schedules, show tasks — 3.79.0
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS is_tentative INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS deleted_by INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS tentative_owner_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS tentative_project_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS schedule_follows_show_id INTEGER '
        f'REFERENCES "{app_schema}".shows(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS schedule_follow_offset INTEGER DEFAULT 0',
        # Stale-draft reminder stamp (tentative shows idle N days).
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS tentative_stale_alerted_at TIMESTAMP DEFAULT NULL',
        f'CREATE INDEX IF NOT EXISTS idx_shows_tentative ON "{app_schema}".shows(tentative_owner_id) '
        f'WHERE is_tentative = 1',
        f'CREATE INDEX IF NOT EXISTS idx_shows_follows ON "{app_schema}".shows(schedule_follows_show_id) '
        f'WHERE schedule_follows_show_id IS NOT NULL',
        f"ALTER TABLE \"{app_schema}\".pm_tasks ADD COLUMN IF NOT EXISTS kind TEXT DEFAULT 'task'",
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS last_saved_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS last_saved_at TIMESTAMP',
        f"ALTER TABLE \"{app_schema}\".shows ADD COLUMN IF NOT EXISTS performance_company TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS load_in_date DATE DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".shows ADD COLUMN IF NOT EXISTS load_in_time TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS load_out_date DATE DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".shows ADD COLUMN IF NOT EXISTS load_out_time TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".export_log ADD COLUMN IF NOT EXISTS pdf_data BYTEA',
        f"ALTER TABLE \"{app_schema}\".export_log ADD COLUMN IF NOT EXISTS filename TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".export_log ADD COLUMN IF NOT EXISTS s3_key TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".export_log ADD COLUMN IF NOT EXISTS content_hash TEXT DEFAULT NULL',
        # Drop NOT NULL constraints so S3-migrated rows can have NULL file data
        f'ALTER TABLE "{app_schema}".show_attachments ALTER COLUMN file_data DROP NOT NULL',
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS s3_key TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS field_key TEXT DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".show_attachments ADD COLUMN IF NOT EXISTS description TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".show_external_rentals ADD COLUMN IF NOT EXISTS s3_key TEXT DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".asset_types ADD COLUMN IF NOT EXISTS supplier_name TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".asset_types ADD COLUMN IF NOT EXISTS supplier_contact TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS is_retired INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS retired_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS weekly_rate DOUBLE PRECISION DEFAULT 0.0',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS is_system INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS is_package INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS photo_s3_key TEXT DEFAULT NULL',
        # 3.1.0 file redundancy: SHA-256 of each stored file's (uncompressed)
        # content, so S3 <-> DB copies can be verified and re-runs skip dups.
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS content_sha256 TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".export_log ADD COLUMN IF NOT EXISTS content_sha256 TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS content_sha256 TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".show_external_rentals ADD COLUMN IF NOT EXISTS content_sha256 TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".pdf_templates ADD COLUMN IF NOT EXISTS content_sha256 TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS hide_from_pm INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_types ADD COLUMN IF NOT EXISTS allow_unit_selection INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_type_system_members ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 1',
        f'ALTER TABLE "{app_schema}".show_assets ADD COLUMN IF NOT EXISTS asset_item_id INTEGER REFERENCES "{app_schema}".asset_items(id) ON DELETE SET NULL',
        f'CREATE INDEX IF NOT EXISTS idx_show_assets_item ON "{app_schema}".show_assets(asset_item_id)',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS advance_recipient INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS production_recipient INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS postnotes_recipient INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS system_recipient INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS venue_filter TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS postnotes_version INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".position_categories ADD COLUMN IF NOT EXISTS is_venue INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".pay_rate_levels ADD COLUMN IF NOT EXISTS include_in_estimate INTEGER DEFAULT 1',
        f'ALTER TABLE "{app_schema}".crew_members ADD COLUMN IF NOT EXISTS rate_level_id INTEGER '
        f'REFERENCES "{app_schema}".pay_rate_levels(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".job_positions ADD COLUMN IF NOT EXISTS override_rate DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".job_positions ADD COLUMN IF NOT EXISTS venue TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".job_positions ADD COLUMN IF NOT EXISTS is_training INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".crew_qualifications ADD COLUMN IF NOT EXISTS status INTEGER DEFAULT 2',
        f'ALTER TABLE "{app_schema}".crew_members ADD COLUMN IF NOT EXISTS training_notes TEXT DEFAULT \'\'',
        # 3.25.0: technicians archive instead of being deleted, so their
        # skills and the names on past shifts/reports survive.
        f'ALTER TABLE "{app_schema}".crew_members ADD COLUMN IF NOT EXISTS is_archived INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".crew_members ADD COLUMN IF NOT EXISTS archived_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS is_training_shift INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".overhead_labor_requests ADD COLUMN IF NOT EXISTS is_training_shift INTEGER DEFAULT 0',
        f'''INSERT INTO "{app_schema}".show_labor_billable_items (show_id, billable_item_id)
            SELECT s.id, b.id
            FROM "{app_schema}".shows s
            CROSS JOIN "{app_schema}".labor_billable_items b
            ON CONFLICT DO NOTHING''',
        f'ALTER TABLE "{app_schema}".form_sections ADD COLUMN IF NOT EXISTS default_open INTEGER DEFAULT 1',
        f'ALTER TABLE "{app_schema}".form_sections ADD COLUMN IF NOT EXISTS asset_category_id INTEGER REFERENCES "{app_schema}".asset_categories(id) ON DELETE SET NULL',
        # Arts group contact & notes fields (added to PG_SCHEMA later —
        # pre-existing PG tables need the columns backfilled here).
        f"ALTER TABLE \"{app_schema}\".arts_groups ADD COLUMN IF NOT EXISTS primary_contact_name TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".arts_groups ADD COLUMN IF NOT EXISTS primary_contact_email TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".arts_groups ADD COLUMN IF NOT EXISTS primary_contact_phone TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".arts_groups ADD COLUMN IF NOT EXISTS notes TEXT DEFAULT ''",
        # Internal arts group (3.99.0): its shows' gear is savings, not income.
        f"ALTER TABLE \"{app_schema}\".arts_groups ADD COLUMN IF NOT EXISTS is_internal INTEGER DEFAULT 0",
        f'ALTER TABLE "{app_schema}".schedule_rows ADD COLUMN IF NOT EXISTS perf_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".schedule_rows ADD COLUMN IF NOT EXISTS day_date TEXT DEFAULT NULL',
        # 3.30.0: why a version exists ("Restored version from …", "Imported from …").
        f'ALTER TABLE "{app_schema}".form_history ADD COLUMN IF NOT EXISTS note TEXT DEFAULT NULL',
        # 3.32.2: the version list's change summary, computed once at save time.
        f'ALTER TABLE "{app_schema}".form_history ADD COLUMN IF NOT EXISTS summary_json TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS assets_approved INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS assets_approved_by INTEGER',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS assets_approved_at TIMESTAMP',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS assets_approval_snapshot TEXT',
        # 3.22.0: the approved gear itself (JSON), so the re-approval email can
        # say exactly what was added / removed / changed since approval.
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS assets_approval_lines TEXT',
        # 3.23.0: searchable email log + resend (email_messages holds the body).
        f'ALTER TABLE "{app_schema}".email_outbox_log ADD COLUMN IF NOT EXISTS message_id INTEGER REFERENCES "{app_schema}".email_messages(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".email_outbox_log ADD COLUMN IF NOT EXISTS smtp_code TEXT DEFAULT \'\'',
        f'ALTER TABLE "{app_schema}".email_outbox_log ADD COLUMN IF NOT EXISTS show_id INTEGER REFERENCES "{app_schema}".shows(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".email_outbox_log ADD COLUMN IF NOT EXISTS resend_of INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".email_send_errors ADD COLUMN IF NOT EXISTS message_id INTEGER REFERENCES "{app_schema}".email_messages(id) ON DELETE SET NULL',
        f'CREATE INDEX IF NOT EXISTS idx_email_outbox_log_recipient ON "{app_schema}".email_outbox_log(lower(recipient))',
        f'CREATE INDEX IF NOT EXISTS idx_email_outbox_log_message ON "{app_schema}".email_outbox_log(message_id)',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS ai_hint TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS display_as TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS allow_multi INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS auto_select_visible INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS hide_from_pdf INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS upload_button_only INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS notes_content TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS alert_departments TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS alert_contact_ids TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS pdf_template_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS user_id INTEGER',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS is_test INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS prism_status TEXT DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".shows ADD COLUMN IF NOT EXISTS show_mode TEXT DEFAULT 'show'",
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS mode_filter TEXT DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".schedule_meta_fields ADD COLUMN IF NOT EXISTS show_in_contacts INTEGER DEFAULT 0',
        # Retire instead of delete (3.87.0): a removed form section / field /
        # schedule header field keeps its row, so shows that hold a value
        # still show it. NULL = active.
        f'ALTER TABLE "{app_schema}".form_sections ADD COLUMN IF NOT EXISTS retired_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".form_fields ADD COLUMN IF NOT EXISTS retired_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".schedule_meta_fields ADD COLUMN IF NOT EXISTS retired_at TIMESTAMP DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".labor_requests ADD COLUMN IF NOT EXISTS break_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".labor_requests ADD COLUMN IF NOT EXISTS break_end TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".labor_requests ADD COLUMN IF NOT EXISTS break2_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".labor_requests ADD COLUMN IF NOT EXISTS break2_end TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".labor_requests ADD COLUMN IF NOT EXISTS notes TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".shows ADD COLUMN IF NOT EXISTS labor_notes TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS break2_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS break2_end TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_break2_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_break2_end TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_templates ADD COLUMN IF NOT EXISTS break2_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_templates ADD COLUMN IF NOT EXISTS break2_end TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS work_date DATE',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS is_scheduled INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS scheduled_crew_member_id INTEGER',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS scheduled_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS scheduled_at TIMESTAMP',
        f'ALTER TABLE "{app_schema}".labor_requests ADD COLUMN IF NOT EXISTS settlement_removed_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".show_comments ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP',
        f'ALTER TABLE "{app_schema}".show_comments ADD COLUMN IF NOT EXISTS deleted_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".show_comments ADD COLUMN IF NOT EXISTS edited_at TIMESTAMP',
        # 3.25.0: a comment outlives its author's account (FK swap below).
        f"ALTER TABLE \"{app_schema}\".show_comments ADD COLUMN IF NOT EXISTS author_name TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".show_comments ALTER COLUMN user_id DROP NOT NULL',
        # 3.47.0: inbox emails — a mention notification is emailed once.
        f'ALTER TABLE "{app_schema}".notifications ADD COLUMN IF NOT EXISTS emailed_at TIMESTAMP DEFAULT NULL',
        # 3.47.0: a comment posted from a Messages conversation (chat_module).
        f'ALTER TABLE "{app_schema}".show_comments ADD COLUMN IF NOT EXISTS chat_thread_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".contacts ADD COLUMN IF NOT EXISTS report_recipient INTEGER DEFAULT 0',
        f"ALTER TABLE \"{app_schema}\".asset_items ADD COLUMN IF NOT EXISTS condition TEXT DEFAULT 'good'",
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS year_purchased INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS purchase_value DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS depreciation_years INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS warranty_expires DATE DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS depreciation_start_date DATE DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS replacement_cost DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS is_container INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS container_item_id INTEGER '
        f'REFERENCES "{app_schema}".asset_items(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".asset_items ADD COLUMN IF NOT EXISTS system_type_id INTEGER '
        f'REFERENCES "{app_schema}".asset_types(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".audit_log ADD COLUMN IF NOT EXISTS undone_at TIMESTAMP',
        f'ALTER TABLE "{app_schema}".audit_log ADD COLUMN IF NOT EXISTS undone_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".audit_log ADD COLUMN IF NOT EXISTS undone_by_log_id INTEGER '
        f'REFERENCES "{app_schema}".audit_log(id) ON DELETE SET NULL',
        # 3.94.0: field-level audit — show name stamped per row (survives a
        # deleted show), and "saved with no changes" rows.
        f'ALTER TABLE "{app_schema}".audit_log ADD COLUMN IF NOT EXISTS show_name TEXT',
        f'ALTER TABLE "{app_schema}".audit_log ADD COLUMN IF NOT EXISTS no_change INTEGER NOT NULL DEFAULT 0',
        # ── Overhead & Project Crew ──────────────────────────────────────
        f'ALTER TABLE "{app_schema}".overhead_labor_groups ADD COLUMN IF NOT EXISTS project_id INTEGER '
        f'REFERENCES "{app_schema}".overhead_projects(id) ON DELETE SET NULL',
        f'CREATE INDEX IF NOT EXISTS idx_oh_groups_project ON "{app_schema}".overhead_labor_groups(project_id, work_date)',
        f'ALTER TABLE "{app_schema}".overhead_labor_groups ADD COLUMN IF NOT EXISTS created_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".overhead_labor_requests ADD COLUMN IF NOT EXISTS template_id INTEGER',
        f'ALTER TABLE "{app_schema}".overhead_labor_requests ADD COLUMN IF NOT EXISTS pay_rate_snapshot DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".overhead_labor_requests ADD COLUMN IF NOT EXISTS pay_rate_level_id_snapshot INTEGER DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_in_time TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_out_time TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_break_start TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS actual_break_end TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_labor_requests ADD COLUMN IF NOT EXISTS notes TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".overhead_labor_requests ADD COLUMN IF NOT EXISTS created_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f"ALTER TABLE \"{app_schema}\".overhead_projects ADD COLUMN IF NOT EXISTS description TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_projects ADD COLUMN IF NOT EXISTS client_name TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_projects ADD COLUMN IF NOT EXISTS billing_code TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".overhead_projects ADD COLUMN IF NOT EXISTS color TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".overhead_projects ADD COLUMN IF NOT EXISTS archived INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".overhead_projects ADD COLUMN IF NOT EXISTS created_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".show_assets ADD COLUMN IF NOT EXISTS original_locked_price DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS cast_count INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS crew_count INTEGER DEFAULT NULL',
        # Attachment archive (soft delete) — 2.36.0
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS deleted_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        f'ALTER TABLE "{app_schema}".show_attachments ADD COLUMN IF NOT EXISTS is_compressed INTEGER DEFAULT 0',
        # Manually added billable hours (prep work etc.) — 2.44.0
        f'ALTER TABLE "{app_schema}".post_show_labor ADD COLUMN IF NOT EXISTS is_added_hours INTEGER DEFAULT 0',
        f'ALTER TABLE "{app_schema}".post_show_labor ADD COLUMN IF NOT EXISTS manual_hours DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".post_show_labor ADD COLUMN IF NOT EXISTS crew_member_id INTEGER',
        # Per-venue banner text color on paperwork — 3.6.0
        f"ALTER TABLE \"{app_schema}\".venue_colors ADD COLUMN IF NOT EXISTS banner_text_color TEXT NOT NULL DEFAULT ''",
        # Restore-from-archive date (auto-archive grace restarts) — 3.6.0
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS restored_on DATE DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS archived_on DATE DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS is_cancelled INTEGER DEFAULT 0',
        # Production schedule auto-issue — 3.81.0
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS schedule_auto_issued_for DATE DEFAULT NULL',
        # "Settle Now" — post-show labor settled explicitly — 3.6.0
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS labor_settled_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".shows ADD COLUMN IF NOT EXISTS labor_settled_by INTEGER '
        f'REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL',
        # Performance Company special asset rates — 3.8.0
        f'ALTER TABLE "{app_schema}".show_assets ADD COLUMN IF NOT EXISTS rate_company TEXT DEFAULT NULL',
        # Company rates get effective month ranges + an id key — 3.19.0
        # (the old (type, company) primary key is swapped below).
        f'ALTER TABLE "{app_schema}".asset_company_rates ADD COLUMN IF NOT EXISTS id SERIAL',
        f'ALTER TABLE "{app_schema}".asset_company_rates ADD COLUMN IF NOT EXISTS start_month DATE DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".asset_company_rates ADD COLUMN IF NOT EXISTS end_month DATE DEFAULT NULL',
        # Piano Tuning's production-schedule row — 3.9.0
        f'ALTER TABLE "{app_schema}".schedule_rows ADD COLUMN IF NOT EXISTS piano_tuning_id INTEGER DEFAULT NULL',
        # Fire Watch: its schedule row and its charge line
        f'ALTER TABLE "{app_schema}".schedule_rows ADD COLUMN IF NOT EXISTS fire_watch_id INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".show_external_rentals ADD COLUMN IF NOT EXISTS fire_watch_id INTEGER DEFAULT NULL',
        f'CREATE INDEX IF NOT EXISTS idx_show_external_rentals_fire ON "{app_schema}".show_external_rentals(fire_watch_id)',
        # Fire Watch by the hour + the special effects permit (3.111.0)
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS hours INTEGER DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS permit_amount DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS first_amount DOUBLE PRECISION DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS hour_amount DOUBLE PRECISION DEFAULT NULL',
        # One fire watch with a list of times (3.113.0)
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS times TEXT DEFAULT \'\'',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS last_end TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS notices TEXT DEFAULT \'\'',
        # Fire Watch by 4-hour blocks or by the hour (3.116.0)
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS price_mode TEXT DEFAULT \'\'',
        f'ALTER TABLE "{app_schema}".fire_watches ADD COLUMN IF NOT EXISTS attachment_id INTEGER DEFAULT NULL',
        # Row highlight color, 1-4 (3.104.0)
        f'ALTER TABLE "{app_schema}".schedule_rows ADD COLUMN IF NOT EXISTS highlight TEXT DEFAULT \'\'',
        f'ALTER TABLE "{app_schema}".schedule_template_rows ADD COLUMN IF NOT EXISTS highlight TEXT DEFAULT \'\'',
        # Piano picked from the asset list (Piano category) — 3.9.1
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS piano_asset_type_id INTEGER DEFAULT NULL',
        # A tuning's charge + paperwork = a linked external rental — 3.9.1
        f'ALTER TABLE "{app_schema}".show_external_rentals ADD COLUMN IF NOT EXISTS piano_tuning_id INTEGER DEFAULT NULL',
        f'CREATE INDEX IF NOT EXISTS idx_show_external_rentals_piano ON "{app_schema}".show_external_rentals(piano_tuning_id)',
        # 3.47.0: a tuning's cost stays on the show (Assets tab, reports) but
        # is billed on the invoices only when the manager ticks it. Default 0.
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS bill_on_invoice INTEGER DEFAULT 0',
        # Piano tuning vendor list — 3.10.2
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS piano_vendor_id INTEGER DEFAULT NULL',
        # 3.18.0: house tunings (maintenance etc.) have no show.
        f'ALTER TABLE "{app_schema}".piano_tunings ALTER COLUMN show_id DROP NOT NULL',
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS purpose TEXT DEFAULT \'\'',
        # 3.17.0: the specific piano unit (S/N) — unit-aware tunings.
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS piano_asset_item_id INTEGER DEFAULT NULL',
        # PM "Request cancellation" — 3.10.4
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS cancel_requested_at TIMESTAMP DEFAULT NULL',
        f'ALTER TABLE "{app_schema}".piano_tunings ADD COLUMN IF NOT EXISTS cancel_requested_by INTEGER DEFAULT NULL',
        f"ALTER TABLE \"{app_schema}\".piano_tunings ADD COLUMN IF NOT EXISTS cancel_request_note TEXT DEFAULT ''",
        # A completed tuning's Service entry in the unit's log — 3.19.0
        f'ALTER TABLE "{app_schema}".asset_logs ADD COLUMN IF NOT EXISTS piano_tuning_id INTEGER DEFAULT NULL',
        f'CREATE INDEX IF NOT EXISTS idx_asset_logs_piano ON "{app_schema}".asset_logs(piano_tuning_id)',
        # 3.49.0: the "tasks and projects" email switch (optional Projects
        # module). Shown and honoured only for users with module access.
        f'ALTER TABLE "{app_schema}".user_notify_prefs ADD COLUMN IF NOT EXISTS email_tasks INTEGER DEFAULT 1',
        # 3.55.0: AI queue — per-server Ollama state in the heartbeat, and
        # AI slots that a long job keeps alive with a heartbeat.
        f'ALTER TABLE "{app_schema}".cluster_instances ADD COLUMN IF NOT EXISTS ai_state TEXT',
        f'ALTER TABLE "{app_schema}".cluster_instances ADD COLUMN IF NOT EXISTS ai_checked_at TIMESTAMP',
        # "Switch server" hand-off (3.56.0): each server's CLUSTER_SELF_URL.
        f'ALTER TABLE "{app_schema}".cluster_instances ADD COLUMN IF NOT EXISTS public_url TEXT',
        f"ALTER TABLE \"{app_schema}\".ai_sessions ADD COLUMN IF NOT EXISTS kind TEXT DEFAULT 'extract'",
        f'ALTER TABLE "{app_schema}".ai_sessions ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMP',
        # 3.56.2: a TEST_MODE server sharing production's DB keeps its own
        # AI slots (counted and pruned per test_mode, like ai_jobs).
        f'ALTER TABLE "{app_schema}".ai_sessions ADD COLUMN IF NOT EXISTS test_mode INTEGER NOT NULL DEFAULT 0',
        # Weekly summaries share model output across with/without-labor runs
        # by a hash of exactly what the model is given.
        f'ALTER TABLE "{app_schema}".ai_jobs ADD COLUMN IF NOT EXISTS model_hash TEXT',
        # 3.58.0: what was sent to the model and what it answered, per call
        # (Settings → AI → History, admin only; trimmed after 30 days).
        f'ALTER TABLE "{app_schema}".ai_jobs ADD COLUMN IF NOT EXISTS transcript_json TEXT',
        # 3.66.5: where the model calls were PROCESSED — the AI node's host
        # name when it answered, the app server's only for its own Ollama
        # (claimed_by stays the app server that ran the job).
        f'ALTER TABLE "{app_schema}".ai_jobs ADD COLUMN IF NOT EXISTS ran_on TEXT',
        # 3.63.0: the AI review pass's verdict on a guest comment, beside the
        # keyword one it never overwrites (guest_comments_module._TECH_SQL).
        # 3.62.0 shipped the table without them, so an upgrade needs these.
        f'ALTER TABLE "{app_schema}".guest_comments ADD COLUMN IF NOT EXISTS ai_technical INTEGER',
        f"ALTER TABLE \"{app_schema}\".guest_comments ADD COLUMN IF NOT EXISTS ai_areas TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comments ADD COLUMN IF NOT EXISTS ai_note TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comments ADD COLUMN IF NOT EXISTS ai_model TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".guest_comments ADD COLUMN IF NOT EXISTS ai_prompt_version INTEGER',
        f'ALTER TABLE "{app_schema}".guest_comments ADD COLUMN IF NOT EXISTS ai_at TIMESTAMP',
        # 3.73.0: a discarded guest comment keeps a copy for the kept / discarded CSV.
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS comment_text TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS venue_raw TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS show_raw TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".guest_comment_discards ADD COLUMN IF NOT EXISTS show_date DATE',
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS show_time TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS sentiment TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".guest_comment_discards ADD COLUMN IF NOT EXISTS keyword_technical INTEGER',
        f'ALTER TABLE "{app_schema}".guest_comment_discards ADD COLUMN IF NOT EXISTS ai_technical INTEGER',
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS ai_note TEXT DEFAULT ''",
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS ai_model TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".guest_comment_discards ADD COLUMN IF NOT EXISTS ai_at TIMESTAMP',
        f"ALTER TABLE \"{app_schema}\".guest_comment_discards ADD COLUMN IF NOT EXISTS discarded_by TEXT DEFAULT ''",
        f'ALTER TABLE "{app_schema}".guest_comment_discards ADD COLUMN IF NOT EXISTS import_id INTEGER',
    ]

    shared_alters = [
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS theme TEXT DEFAULT 'dark'",
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS last_login TIMESTAMP',
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS last_conn_path TEXT DEFAULT ''",
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS last_conn_ip TEXT DEFAULT ''",
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS last_conn_at TIMESTAMP',
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS email TEXT DEFAULT ''",
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_readonly INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS email_confirmed INTEGER DEFAULT 1',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS pending_approval INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS must_change_password INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_scheduler INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_asset_manager INTEGER DEFAULT 0',
        # Piano Tuning manager permission — 3.9.0
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_piano_manager INTEGER DEFAULT 0',
        # Fire Watch manager permission
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_fire_watch_manager INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_document_viewer INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS viewer_venues TEXT DEFAULT NULL',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS viewer_doc_types TEXT DEFAULT NULL',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS viewer_labor_overview INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS viewer_show_calendar INTEGER DEFAULT 0',
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS home_layout TEXT DEFAULT 'columns'",
        f"ALTER TABLE \"{shared_schema}\".users ADD COLUMN IF NOT EXISTS home_density TEXT DEFAULT 'normal'",
        # Cross-app account flags — read by OTHER apps that share this
        # user directory; 321Theater never reads them itself.
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_app_user INTEGER DEFAULT 0',
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_app_admin INTEGER DEFAULT 0',
        # Account lock — blocks login without deleting the account or its data.
        f'ALTER TABLE "{shared_schema}".users ADD COLUMN IF NOT EXISTS is_locked INTEGER DEFAULT 0',
        # Site-message audience groups (3.2.0): JSON list of group keys, NULL =
        # everyone. Apps that don't know the column keep showing every message.
        f'ALTER TABLE "{shared_schema}".site_messages ADD COLUMN IF NOT EXISTS audience TEXT DEFAULT NULL',
    ]

    if cat is None:
        cat = _catalog(cur, app_schema, shared_schema)
    if billable_is_new is None:
        billable_is_new = (app_schema, 'show_labor_billable_items') not in cat['tables']
    # 3.6.0's one-time "Settle Now" upgrade runs in the same transaction that
    # first adds shows.labor_settled_at, so it happens exactly once (a failed
    # start rolls both back and retries). Fresh installs create the column in
    # PG_SCHEMA and have nothing to upgrade.
    settle_is_new = ((app_schema, 'shows') in cat['tables']
                     and (app_schema, 'shows', 'labor_settled_at') not in cat['cols'])
    # 3.51.0: shows archived by hand before the upgrade get archived_on from
    # the audit log, once, in the transaction that first adds the column.
    archived_on_is_new = ((app_schema, 'shows') in cat['tables']
                          and (app_schema, 'shows', 'archived_on') not in cat['cols'])
    # 3.52.0: archived shows whose archive date is before their show date are
    # marked cancelled, once, in the transaction that first adds the column.
    cancelled_is_new = ((app_schema, 'shows') in cat['tables']
                        and (app_schema, 'shows', 'is_cancelled') not in cat['cols'])
    # 3.9.1: costed 3.9.0 piano tunings get their external-rental line once,
    # in the transaction that first adds show_external_rentals.piano_tuning_id.
    piano_er_is_new = ((app_schema, 'show_external_rentals') in cat['tables']
                       and (app_schema, 'piano_tunings') in cat['tables']
                       and (app_schema, 'show_external_rentals', 'piano_tuning_id')
                       not in cat['cols'])
    # 3.19.0: tunings already completed get their Service entry in the
    # piano unit's log once, in the transaction that first adds
    # asset_logs.piano_tuning_id (the app keeps it in step after that).
    piano_log_is_new = ((app_schema, 'asset_logs') in cat['tables']
                        and (app_schema, 'piano_tunings') in cat['tables']
                        and (app_schema, 'asset_logs', 'piano_tuning_id') not in cat['cols'])
    # 3.22.0: shows approved before assets_approval_lines existed record
    # their current gear as the approved set once (an approved show's gear
    # IS its approved state — any divergence clears assets_approved), in the
    # transaction that first adds the column. Shape = app.py's
    # _asset_approval_state().
    approval_lines_is_new = ((app_schema, 'shows') in cat['tables']
                             and (app_schema, 'shows', 'assets_approval_lines')
                             not in cat['cols'])
    # 3.25.0: one-time data steps, in the transaction that first adds
    # show_comments.author_name / crew_members.is_archived.
    comment_author_is_new = ((app_schema, 'show_comments') in cat['tables']
                             and (app_schema, 'show_comments', 'author_name') not in cat['cols'])
    # 3.67.0: tasks become multi-assignee (pm_task_assignees, created by
    # PG_SCHEMA). Copy each task's single assignee_id into it ONCE, in the
    # transaction that first adds pm_task_deps.overlap_days (same release),
    # so a fresh install (column already there) and later starts never re-run it.
    pm_assignees_is_new = ((app_schema, 'pm_task_deps') in cat['tables']
                           and (app_schema, 'pm_task_deps', 'overlap_days') not in cat['cols'])
    # 3.93.0: the 3.92.0 branch's estimate_packages (rental kind) become
    # External Rentals catalog types once, in the transaction that first adds
    # asset_categories.is_external_rental. A fresh install has no
    # estimate_packages table (it left PG_SCHEMA) and nothing is seeded.
    ext_catalog_is_new = ((app_schema, 'asset_categories') in cat['tables']
                          and (app_schema, 'estimate_packages') in cat['tables']
                          and (app_schema, 'asset_categories', 'is_external_rental')
                          not in cat['cols'])
    # 3.102.0: an estimate's labor block is a flat fee + a note, no job
    # positions. Write each block's old position rows into its note ONCE, in
    # the transaction that first adds flat_fee. The old rows table left
    # PG_SCHEMA; an upgraded database keeps it, unread.
    labor_flat_is_new = ((app_schema, 'estimate_labor_block_rows') in cat['tables']
                         and (app_schema, 'estimate_labor_blocks', 'flat_fee') not in cat['cols'])
    crew_archive_is_new = ((app_schema, 'crew_members') in cat['tables']
                           and (app_schema, 'crew_members', 'is_archived') not in cat['cols'])
    # Older one-time steps, in the transaction that first adds their column.
    piano_vendor_is_new, locked_price_is_new, cast_is_new, crew_is_new = (
        (app_schema, t) in cat['tables'] and (app_schema, t, c) not in cat['cols']
        for t, c in (('piano_tunings', 'piano_vendor_id'), ('show_assets', 'original_locked_price'),
                     ('shows', 'cast_count'), ('shows', 'crew_count')))
    n = 0
    for sql in app_alters + shared_alters:
        if 'INSERT INTO' in sql and 'show_labor_billable_items' in sql:
            # One-time backfill for when the per-show selection table is first
            # created. Re-running it on every start re-enabled every billable
            # item on every show, undoing PMs' deliberate unchecks (a removed
            # parking charge reappeared on the invoice after each restart).
            if not billable_is_new:
                continue
        elif _already_applied(sql, cat, app_schema):
            continue
        cur.execute(sql)
        n += 1

    # Data backfills. Each runs in its own SAVEPOINT so one failure can't
    # silently abort the rest of the migration transaction, and each only
    # touches rows it actually changes (no whole-table row locks per start).
    def _backfill(label, sql, params=None):
        cur.execute('SAVEPOINT _bf')
        try:
            cur.execute(sql, params)
            cur.execute('RELEASE SAVEPOINT _bf')
        except Exception as e:
            cur.execute('ROLLBACK TO SAVEPOINT _bf')
            print(f"[migrate_pg] {label} backfill warning: {e}")
    if settle_is_new:
        _settle_now_upgrade(cur, app_schema)
    if archived_on_is_new:
        # Only a manual archive leaves a SHOW_ARCHIVE audit row; one older
        # than the show's last restore belongs to an earlier archive. Shows
        # the auto-archiver closed (always after their last day) stay NULL.
        _backfill('shows.archived_on', f'''
            UPDATE "{app_schema}".shows s
               SET archived_on = x.d
              FROM (SELECT a.show_id, MAX(a.timestamp)::date AS d
                      FROM "{app_schema}".audit_log a
                     WHERE a.action = 'SHOW_ARCHIVE' AND a.show_id IS NOT NULL
                       AND a.timestamp > COALESCE(
                             (SELECT MAX(r.timestamp) FROM "{app_schema}".audit_log r
                               WHERE r.action = 'SHOW_RESTORE' AND r.show_id = a.show_id),
                             TIMESTAMP '1900-01-01')
                     GROUP BY a.show_id) x
             WHERE x.show_id = s.id AND s.status = 'archived'
               AND s.archived_on IS NULL''')
    if cancelled_is_new:
        # After the archived_on step above (an upgrade from before 3.51.0
        # runs both in this start). Same "first date" as app.py
        # _SHOW_FIRST_DATE_SQL.
        _backfill('shows.is_cancelled', f'''
            UPDATE "{app_schema}".shows s SET is_cancelled = 1
             WHERE s.status = 'archived' AND s.archived_on IS NOT NULL
               AND s.archived_on < COALESCE(LEAST(s.show_date,
                          (SELECT MIN(p.perf_date) FROM "{app_schema}".show_performances p
                            WHERE p.show_id = s.id)), s.load_in_date)''')
    if piano_er_is_new:
        _backfill('piano external-rental', f'''
            INSERT INTO "{app_schema}".show_external_rentals
                (show_id, description, cost, pdf_filename, sort_order, piano_tuning_id)
            SELECT t.show_id,
                   'Piano tuning' || CASE WHEN COALESCE(t.piano, '') <> ''
                                          THEN ' — ' || t.piano ELSE '' END
                   || COALESCE(' (' || COALESCE(t.tuning_date, t.requested_date)::text || ')', ''),
                   t.cost, '', 1000 + t.id, t.id
            FROM "{app_schema}".piano_tunings t
            WHERE t.status <> 'cancelled' AND t.cost IS NOT NULL''')
    if ext_catalog_is_new:
        # Only when there is something to copy: no empty category appears.
        _backfill('external rental catalog', f'''
            WITH src AS (
                SELECT p.* FROM "{app_schema}".estimate_packages p
                 WHERE COALESCE(p.kind, 'rental') = 'rental'),
            cat AS (
                INSERT INTO "{app_schema}".asset_categories (name, sort_order, is_external_rental)
                SELECT 'External Rentals',
                       COALESCE((SELECT MAX(sort_order) FROM "{app_schema}".asset_categories), 0) + 1, 1
                 WHERE EXISTS (SELECT 1 FROM src)
                RETURNING id)
            INSERT INTO "{app_schema}".asset_types
                (category_id, name, supplier_name, description, ext_rate, ext_rate_basis,
                 track_quantity, sort_order)
            SELECT cat.id, src.name, COALESCE(src.vendor, ''), COALESCE(src.description, ''),
                   COALESCE(src.rate, 0),
                   CASE WHEN src.rate_basis IN ('flat', 'day', 'week') THEN src.rate_basis ELSE 'flat' END,
                   0, COALESCE(src.sort_order, 0)
              FROM src CROSS JOIN cat''')
    if labor_flat_is_new:
        # The fee stays NULL: the house rates the old rows used are not what
        # a vendor charges, so a person types it.
        _backfill('estimate external labor notes', f'''
            UPDATE "{app_schema}".estimate_labor_blocks b
               SET notes = CASE WHEN COALESCE(b.notes, '') <> '' THEN b.notes || E'\\n' ELSE '' END
                           || x.crew || ' (' || COALESCE(b.default_hours, 10)::text || ' h each day, '
                           || COALESCE(b.default_days, 1)::text
                           || CASE WHEN COALESCE(b.default_days, 1) = 1 THEN ' day)' ELSE ' days)' END
              FROM (SELECT r.block_id,
                           string_agg(COALESCE(r.quantity, 1)::text || ' × '
                                      || COALESCE(p.name, 'removed position'),
                                      ', ' ORDER BY r.sort_order, r.id) AS crew
                      FROM "{app_schema}".estimate_labor_block_rows r
                      LEFT JOIN "{app_schema}".job_positions p ON p.id = r.position_id
                     GROUP BY r.block_id) x
             WHERE x.block_id = b.id''')
    # 3.19.0: asset_company_rates is keyed by id (one company may hold
    # several dated periods per type). Upgrades still carry the 3.8.0
    # (asset_type_id, company) primary key: swap it once. A catalog read
    # first, so a normal start takes no lock.
    cur.execute("""
        SELECT c.conname, ARRAY(SELECT a.attname::text FROM pg_attribute a
                                WHERE a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
                                ORDER BY a.attname) AS cols
        FROM pg_constraint c
        WHERE c.conrelid = to_regclass(%s) AND c.contype = 'p'""",
                (f'"{app_schema}".asset_company_rates',))
    _pk = cur.fetchone()
    if _pk is not None and list(_pk[1]) != ['id']:
        _backfill('company-rate primary key',
                  f'ALTER TABLE "{app_schema}".asset_company_rates '
                  f'DROP CONSTRAINT "{_pk[0]}"; '
                  f'ALTER TABLE "{app_schema}".asset_company_rates ADD PRIMARY KEY (id)')
    if approval_lines_is_new:
        _backfill('approval lines', f'''
            UPDATE "{app_schema}".shows s SET assets_approval_lines = json_build_object(
              'a', COALESCE((SELECT json_agg(json_build_object(
                      't', sa.asset_type_id, 'u', sa.asset_item_id, 'q', sa.quantity,
                      's', sa.rental_start::text, 'e', sa.rental_end::text,
                      'p', sa.locked_price, 'h', COALESCE(sa.is_hidden, 0)) ORDER BY sa.id)
                    FROM "{app_schema}".show_assets sa WHERE sa.show_id = s.id), '[]'::json),
              'x', COALESCE((SELECT json_agg(json_build_object(
                      'd', er.description, 'c', er.cost, 'f', COALESCE(er.pdf_filename, ''))
                      ORDER BY er.id)
                    FROM "{app_schema}".show_external_rentals er
                    WHERE er.show_id = s.id AND er.piano_tuning_id IS NULL), '[]'::json)
            )::text
            WHERE s.assets_approved = 1 AND s.assets_approval_lines IS NULL''')
    if piano_log_is_new:
        # Mirrors app.py's _piano_service_unit (the unit the tuning names,
        # else the one unit of its model pinned on the show, else the
        # model's only unit) and _piano_service_body.
        _backfill('piano service-log', f'''
            INSERT INTO "{app_schema}".asset_logs
                (asset_item_id, user_id, log_date, log_type, body, piano_tuning_id)
            SELECT c.unit_id,
                   (SELECT u.id FROM "{shared_schema}".users u WHERE u.id = c.updated_by),
                   COALESCE(c.tuning_date, c.completed_at::date, c.requested_date, CURRENT_DATE),
                   'service',
                   'Piano tuning #' || c.id || ' — '
                   || CASE WHEN c.show_id IS NULL
                           THEN 'House: ' || COALESCE(NULLIF(c.purpose, ''), 'Maintenance')
                           ELSE COALESCE(c.show_name, 'Show #' || c.show_id) END
                   || CASE WHEN COALESCE(c.vendor, '') <> '' THEN ' · ' || c.vendor ELSE '' END
                   || CASE WHEN c.cost IS NOT NULL
                           THEN ' · $' || to_char(c.cost, 'FM999,999,990.00') ELSE '' END,
                   c.id
            FROM (
                SELECT t.*, s.name AS show_name, COALESCE(
                    (SELECT ai.id FROM "{app_schema}".asset_items ai
                      WHERE ai.id = t.piano_asset_item_id),
                    (SELECT MIN(sa.asset_item_id) FROM "{app_schema}".show_assets sa
                      WHERE sa.show_id = t.show_id AND sa.asset_type_id = t.piano_asset_type_id
                        AND sa.asset_item_id IS NOT NULL
                     HAVING COUNT(DISTINCT sa.asset_item_id) = 1),
                    (SELECT MIN(ai.id) FROM "{app_schema}".asset_items ai
                      WHERE ai.asset_type_id = t.piano_asset_type_id
                        AND COALESCE(ai.status, '') <> 'retired'
                     HAVING COUNT(*) = 1)) AS unit_id
                FROM "{app_schema}".piano_tunings t
                LEFT JOIN "{app_schema}".shows s ON s.id = t.show_id
                WHERE t.status = 'completed'
            ) c
            WHERE c.unit_id IS NOT NULL''')

    # 3.10.2: Piano Tuning's 'sent' (to vendor) status merged into
    # 'scheduled' — touches only rows still marked 'sent'.
    if piano_vendor_is_new:
        _backfill('piano tuning sent→scheduled', f"""
            UPDATE "{app_schema}".piano_tunings SET status = 'scheduled'
            WHERE status = 'sent'""")

    if pm_assignees_is_new:
        _backfill('project task assignees', f"""
            INSERT INTO "{app_schema}".pm_task_assignees (task_id, project_id, user_id, position)
            SELECT t.id, t.project_id, t.assignee_id, 0 FROM "{app_schema}".pm_tasks t
             WHERE t.assignee_id IS NOT NULL
            ON CONFLICT DO NOTHING""")

    # 3.25.0: a show comment outlives its author's account. Name every
    # existing comment once, then swap the user FK from CASCADE (deleting a
    # user deleted all their comments) to SET NULL — catalog read first, so
    # a normal start takes no lock.
    if comment_author_is_new:
        _backfill('comment author names', f"""
            UPDATE "{app_schema}".show_comments sc
               SET author_name = COALESCE(NULLIF(u.display_name, ''), u.username)
              FROM "{shared_schema}".users u
             WHERE u.id = sc.user_id AND COALESCE(sc.author_name, '') = ''""")
    cur.execute("""
        SELECT c.conname FROM pg_constraint c
          JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
         WHERE c.conrelid = to_regclass(%s) AND c.contype = 'f'
           AND a.attname = 'user_id' AND c.confdeltype = 'c'""",
                (f'"{app_schema}".show_comments',))
    for (_fk,) in cur.fetchall():
        _backfill('comment author FK', f'''
            ALTER TABLE "{app_schema}".show_comments DROP CONSTRAINT "{_fk}";
            ALTER TABLE "{app_schema}".show_comments ADD CONSTRAINT "{_fk}"
                FOREIGN KEY (user_id) REFERENCES "{shared_schema}".users(id) ON DELETE SET NULL''')

    # 3.94.0: a deleted show keeps its audit history. audit_log.show_id was
    # ON DELETE SET NULL, so deleting (or merging away) a show detached every
    # audit row it ever had. Drop that FK (catalog read first — a normal
    # start takes no lock), then stamp show_name on rows still linked.
    cur.execute("""
        SELECT c.conname FROM pg_constraint c
          JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
         WHERE c.conrelid = to_regclass(%s) AND c.contype = 'f'
           AND a.attname = 'show_id'""",
                (f'"{app_schema}".audit_log',))
    _audit_show_fks = [r[0] for r in cur.fetchall()]
    for _fk in _audit_show_fks:
        _backfill('audit show FK', f'ALTER TABLE "{app_schema}".audit_log DROP CONSTRAINT "{_fk}"')
    if _audit_show_fks:
        _backfill('audit show names', f"""
            UPDATE "{app_schema}".audit_log a SET show_name = s.name
              FROM "{app_schema}".shows s
             WHERE s.id = a.show_id AND a.show_name IS NULL""")

    # 3.25.0: technicians deleted before archiving existed left their shifts
    # pointing at a missing id (blank name on past shows and reports). Bring
    # back each one still referenced by a labor line as an ARCHIVED
    # technician — from the CREW_MEMBER_DELETE audit snapshot when there is
    # one, else as "Removed technician #id". Their qualifications were
    # cascade-deleted and can't be recovered.
    if crew_archive_is_new:
        _refs = f"""
            SELECT scheduled_crew_member_id AS id FROM "{app_schema}".labor_requests
            UNION SELECT crew_member_id FROM "{app_schema}".post_show_labor
            UNION SELECT scheduled_crew_member_id FROM "{app_schema}".overhead_labor_requests"""
        _backfill('archived technicians from audit', f"""
            INSERT INTO "{app_schema}".crew_members
                (id, name, rate_level_id, sort_order, training_notes, is_archived, archived_at)
            SELECT DISTINCT ON (a.entity_id::int)
                   a.entity_id::int,
                   COALESCE(NULLIF(a.before_json::json->>'name', ''),
                            'Removed technician #' || a.entity_id),
                   (SELECT p.id FROM "{app_schema}".pay_rate_levels p
                     WHERE p.id::text = a.before_json::json->>'rate_level_id'),
                   0, COALESCE(a.before_json::json->>'training_notes', ''), 1, a.timestamp
              FROM "{app_schema}".audit_log a
             WHERE a.action = 'CREW_MEMBER_DELETE' AND a.before_json IS NOT NULL
               AND a.entity_id ~ '^[0-9]{{1,9}}$'
               AND a.entity_id::int IN ({_refs})
               AND NOT EXISTS (SELECT 1 FROM "{app_schema}".crew_members c
                                WHERE c.id = a.entity_id::int)
             ORDER BY a.entity_id::int, a.id DESC""")
        _backfill('archived technicians (no snapshot)', f"""
            INSERT INTO "{app_schema}".crew_members (id, name, sort_order, is_archived, archived_at)
            SELECT r.id, 'Removed technician #' || r.id, 0, 1, CURRENT_TIMESTAMP
              FROM ({_refs}) r
             WHERE r.id IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM "{app_schema}".crew_members c WHERE c.id = r.id)""")

    # 3.16.0: the Piano Tuning panel became the 'piano_tuning' form field
    # type. Until then it was forced in after the Backline section, so ONCE
    # per install put a field where it used to sit (end of Backline, else the
    # last section). Gated on a marker — never re-added after an admin
    # deletes it — and checked in Python first so a normal start takes no
    # lock at all. Fresh installs get it from FORM_FIELDS_SEED.
    _pt_marker = f'piano_tuning_field_seeded:{app_schema}'
    cur.execute(f'SELECT 1 FROM "{shared_schema}".app_settings WHERE key = %s', (_pt_marker,))
    if cur.fetchone() is None:
        _backfill('piano tuning form field', f"""
            WITH sec AS (SELECT id FROM "{app_schema}".form_sections
                          ORDER BY (section_key = 'backline_section') DESC, sort_order DESC, id DESC
                          LIMIT 1)
            INSERT INTO "{app_schema}".form_fields
                (section_id, field_key, label, field_type, sort_order, width_hint)
            SELECT sec.id, 'piano_tuning_requests', 'PIANO TUNING', 'piano_tuning',
                   COALESCE((SELECT MAX(f.sort_order) FROM "{app_schema}".form_fields f
                              WHERE f.section_id = sec.id), 0) + 10, 'full'
              FROM sec
             WHERE NOT EXISTS (SELECT 1 FROM "{app_schema}".form_fields
                                WHERE field_type = 'piano_tuning' OR field_key = 'piano_tuning_requests')""")
        _backfill('piano tuning field marker', f"""
            INSERT INTO "{shared_schema}".app_settings (key, value) VALUES (%s, '1')
            ON CONFLICT (key) DO NOTHING""", (_pt_marker,))

    # The Fire Watch panel: put its field in the form ONCE per install (marker,
    # as above), right after the haze / fog question, else at the end of
    # Special Elements, else of the last section.
    _fw_marker = f'fire_watch_field_seeded:{app_schema}'
    cur.execute(f'SELECT 1 FROM "{shared_schema}".app_settings WHERE key = %s', (_fw_marker,))
    if cur.fetchone() is None:
        cur.execute(f"""
            SELECT s.id, h.sort_order FROM "{app_schema}".form_sections s
              LEFT JOIN "{app_schema}".form_fields h ON h.section_id = s.id
                   AND h.field_key = 'haze_fog_needed' AND h.retired_at IS NULL
             WHERE s.retired_at IS NULL
             ORDER BY (h.id IS NOT NULL) DESC, (s.section_key = 'special_elements') DESC,
                      s.sort_order DESC, s.id DESC LIMIT 1""")
        _sec = cur.fetchone()
        cur.execute(f"""SELECT 1 FROM "{app_schema}".form_fields
                         WHERE field_type = 'fire_watch' OR field_key = 'fire_watch_requests'""")
        if _sec and cur.fetchone() is None:
            if _sec[1] is not None:
                _backfill('fire watch form field: make room', f"""
                    UPDATE "{app_schema}".form_fields SET sort_order = sort_order + 10
                     WHERE section_id = %s AND sort_order > %s""", (_sec[0], _sec[1]))
            _backfill('fire watch form field', f"""
                INSERT INTO "{app_schema}".form_fields
                    (section_id, field_key, label, field_type, sort_order, width_hint)
                SELECT %s, 'fire_watch_requests', 'FIRE WATCH', 'fire_watch',
                       COALESCE(%s, (SELECT MAX(sort_order) FROM "{app_schema}".form_fields
                                      WHERE section_id = %s), 0) + 5, 'full'""",
                      (_sec[0], _sec[1], _sec[0]))
        _backfill('fire watch field marker', f"""
            INSERT INTO "{shared_schema}".app_settings (key, value) VALUES (%s, '1')
            ON CONFLICT (key) DO NOTHING""", (_fw_marker,))

    # 3.18.1: Piano Tuning moved up under Dashboards in the default sidebar.
    # A layout saved in the Sidebar Editor overrides the default, so move it
    # there too — ONCE (marker), so a later re-arrangement by an admin sticks.
    import nav_layout as _nl

    def _nav_once(marker, label, change):
        marker = f'{marker}:{app_schema}'
        cur.execute(f'SELECT 1 FROM "{shared_schema}".app_settings WHERE key = %s', (marker,))
        if cur.fetchone():
            return
        try:
            cur.execute(f'SELECT value FROM "{shared_schema}".app_settings WHERE key = %s',
                        (_nl.NAV_SETTING_KEY,))
            saved = cur.fetchone()
            new = change(saved[0]) if saved and saved[0] else None
            if new:
                _backfill(label, f'''
                    UPDATE "{shared_schema}".app_settings SET value = %s WHERE key = %s''',
                          (new, _nl.NAV_SETTING_KEY))
        except Exception as e:
            print(f"[migrate_pg] {label} skipped: {e}")
        _backfill(f'{label} marker', f'''
            INSERT INTO "{shared_schema}".app_settings (key, value) VALUES (%s, '1')
            ON CONFLICT (key) DO NOTHING''', (marker,))

    _nav_once('nav_piano_moved', 'nav: piano under dashboards',
              lambda v: _nl.move_item_after(v, 'piano_tuning', 'dashboards'))
    # 3.92.0: the new Estimates sidebar item goes under Piano Tuning /
    # Dashboards in a SAVED layout too — ONCE (marker), so an admin's later
    # arrangement sticks. Without a saved layout the default already has it.
    _nav_once('nav_estimates_added', 'nav: estimates item',
              lambda v: _nl.insert_item_after(v, 'estimates', ('piano_tuning', 'dashboards')))

    # original_locked_price for show_assets rows that pre-date the column.
    if locked_price_is_new:
        _backfill('original_locked_price', f"""
            UPDATE "{app_schema}".show_assets
               SET original_locked_price = locked_price
             WHERE original_locked_price IS NULL AND locked_price IS NOT NULL
        """)

    # Dedupe contacts duplicated by the pre-index user→contact backfill race,
    # then create the partial unique index (at most one contact per user, NULLs
    # allowed) so future inserts can't double up.
    # Once the index exists duplicates are impossible, so skip both.
    if (app_schema, 'idx_contacts_user_unique') not in cat['indexes']:
        _backfill('contacts user_id dedupe/index', f"""
            UPDATE "{app_schema}".contacts SET user_id = NULL
             WHERE user_id IS NOT NULL
               AND id NOT IN (
                   SELECT MIN(id) FROM "{app_schema}".contacts
                    WHERE user_id IS NOT NULL
                    GROUP BY user_id
               );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_user_unique
                ON "{app_schema}".contacts(user_id) WHERE user_id IS NOT NULL
        """)

    # shows.cast_count / crew_count from post_show_notes, once: a count that
    # a person cleared later must stay clear.
    for col, is_new in (('cast_count', cast_is_new), ('crew_count', crew_is_new)):
        if not is_new:
            continue
        _backfill(col, f"""
            UPDATE "{app_schema}".shows AS s
               SET {col} = CAST(p.field_value AS INTEGER)
              FROM "{app_schema}".post_show_notes p
             WHERE p.show_id = s.id
               AND p.field_key = %s
               AND p.field_value ~ '^[0-9]{{1,9}}$'
               AND s.{col} IS NULL
        """, (col,))

    return n


_PSL_MARKER = '_post_show_labor_initialized'   # app.py _PSL_INIT_KEY
# Audit actions that mean a PERSON worked on a show's post-show labor.
_PSL_HUMAN_ACTIONS = ['POST_SHOW_LABOR_ADD', 'POST_SHOW_LABOR_EDIT',
                      'POST_SHOW_LABOR_DELETE', 'POST_SHOW_LABOR_PULL']


def _settle_now_upgrade(cur, app_schema, today=None):
    """One-time 3.6.0 data step for "Settle Now", run in the transaction that
    first adds shows.labor_settled_at.

    Before 3.6.0 the post-show labor was snapshotted from the schedule the
    first time anyone opened the show page, often weeks before the show, so
    later schedule changes never reached the settlement. From 3.6.0 nothing
    is pulled until someone presses Settle Now. This step:

    1. Clears the automatic snapshot on shows that have NOT happened yet
       (last performance / load-out / show date is today or later, no
       undated performance) when nobody ever touched it: no post-show labor
       add / edit / delete / re-sync in the audit log, and every row is still
       a verbatim copy of the schedule (actual times == scheduled times, no
       notes, no technician, no added hours, nothing typed in by hand). Those
       shows get the Settle Now button; each gets a POST_SHOW_LABOR_RESET
       audit entry.
    2. Marks every show that still has settlement data (rows or the old
       marker) as settled, dated by its first settlement row — past shows and
       anything a person filled out are left exactly as they were.
    """
    from datetime import date
    today = today or date.today()
    a = f'"{app_schema}"'
    cur.execute('SAVEPOINT _settle_now')
    try:
        cur.execute(f"""
            SELECT s.id,
                   (SELECT COUNT(*) FROM {a}.post_show_labor x WHERE x.show_id = s.id)
              FROM {a}.shows s
             WHERE EXISTS (SELECT 1 FROM {a}.post_show_labor x WHERE x.show_id = s.id)
               AND NOT EXISTS (SELECT 1 FROM {a}.show_performances p
                                WHERE p.show_id = s.id AND p.perf_date IS NULL)
               AND GREATEST((SELECT MAX(p.perf_date) FROM {a}.show_performances p
                              WHERE p.show_id = s.id),
                            s.load_out_date, s.show_date) >= %s
               AND NOT EXISTS (SELECT 1 FROM {a}.audit_log l
                                WHERE l.show_id = s.id AND l.action = ANY(%s))
               AND NOT EXISTS (
                   SELECT 1 FROM {a}.post_show_labor x
                    WHERE x.show_id = s.id AND (
                          COALESCE(x.is_added_hours, 0) <> 0
                       OR COALESCE(x.notes, '') <> ''
                       OR x.crew_member_id IS NOT NULL
                       -- a line typed in by hand (+ Add Line): no schedule
                       -- link and nothing copied from a schedule
                       OR (x.source_request_id IS NULL
                           AND COALESCE(x.sched_in_time, '') = ''
                           AND COALESCE(x.sched_out_time, '') = ''
                           AND COALESCE(x.sched_crew_name, '') = '')
                       OR COALESCE(x.in_time, '')      <> COALESCE(x.sched_in_time, '')
                       OR COALESCE(x.out_time, '')     <> COALESCE(x.sched_out_time, '')
                       OR COALESCE(x.break_start, '')  <> COALESCE(x.sched_break_start, '')
                       OR COALESCE(x.break_end, '')    <> COALESCE(x.sched_break_end, '')
                       OR COALESCE(x.break2_start, '') <> COALESCE(x.sched_break2_start, '')
                       OR COALESCE(x.break2_end, '')   <> COALESCE(x.sched_break2_end, '')))
             ORDER BY s.id
        """, (today, _PSL_HUMAN_ACTIONS))
        reset = cur.fetchall()
        ids = [r[0] for r in reset]
        if ids:
            cur.execute(f'DELETE FROM {a}.post_show_labor WHERE show_id = ANY(%s)', (ids,))
            cur.execute(f'DELETE FROM {a}.post_show_notes WHERE field_key = %s AND show_id = ANY(%s)',
                        (_PSL_MARKER, ids))
            for sid, n_rows in reset:
                cur.execute(
                    f"INSERT INTO {a}.audit_log (username, action, entity_type, entity_id, show_id, detail) "
                    f"VALUES ('system', 'POST_SHOW_LABOR_RESET', 'show', %s, %s, %s)",
                    (str(sid), sid,
                     f'3.6.0 upgrade: cleared the automatic labor snapshot ({n_rows} line(s), '
                     f'never edited, show not yet happened) so the show gets the Settle Now '
                     f'button; it will pull the then-current schedule.'))
        cur.execute(f"""
            UPDATE {a}.shows s
               SET labor_settled_at = COALESCE(
                     (SELECT MIN(x.created_at) FROM {a}.post_show_labor x WHERE x.show_id = s.id),
                     CURRENT_TIMESTAMP)
             WHERE s.labor_settled_at IS NULL
               AND (EXISTS (SELECT 1 FROM {a}.post_show_labor x WHERE x.show_id = s.id)
                    OR EXISTS (SELECT 1 FROM {a}.post_show_notes n
                                WHERE n.show_id = s.id AND n.field_key = %s))
        """, (_PSL_MARKER,))
        settled = cur.rowcount
        cur.execute('RELEASE SAVEPOINT _settle_now')
        print(f"[migrate_pg] Settle Now upgrade: marked {settled} show(s) with existing "
              f"settlement data as settled; cleared the untouched automatic labor snapshot "
              f"on {len(ids)} upcoming show(s)" + (f" (show ids {ids})" if ids else ''))
    except Exception as e:
        cur.execute('ROLLBACK TO SAVEPOINT _settle_now')
        # Settlements that were already pulled still read as settled (the
        # app also honors the old marker), so this degrades safely.
        print(f"[migrate_pg] ERROR: Settle Now upgrade step failed, skipped: {e}")


def _widen_real_columns(cur, app_schema, shared_schema):
    """Convert any remaining REAL (float4) columns to DOUBLE PRECISION.

    SQLite's REAL is a 64-bit double, but PostgreSQL's REAL is a 32-bit
    float (~7 significant digits): money/rate columns carried over from the
    SQLite schema could not hold cents above ~$262k and SQL-side sums
    drifted (1000 × 0.10 → 99.99905). Converting via ::text keeps the value
    the user typed (float4 prints its shortest round-trip form, e.g. '0.1',
    so we don't bake in float4 noise like 0.10000000149). Only touches
    columns still typed `real`, so it is a no-op after the first run and
    never rewrites a table on ordinary startups."""
    cur.execute(
        "SELECT c.table_schema, c.table_name, c.column_name FROM information_schema.columns c "
        "JOIN information_schema.tables t ON t.table_schema = c.table_schema "
        " AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE' "
        "WHERE c.table_schema IN (%s, %s) AND c.data_type = 'real' ORDER BY 1, 2, 3",
        (app_schema, shared_schema))
    cols = cur.fetchall()
    done = 0
    for sch, tbl, col in cols:
        # One savepoint per column + a short lock_timeout: if a column can't be
        # converted right now (a view someone created depends on it, or a long
        # transaction holds its table), skip it with a log line and retry on
        # the next restart — never hang worker boot or roll back the rest.
        cur.execute('SAVEPOINT _widen')
        try:
            cur.execute("SET LOCAL lock_timeout = '5s'")
            cur.execute(f'ALTER TABLE "{sch}"."{tbl}" ALTER COLUMN "{col}" '
                        f'TYPE DOUBLE PRECISION USING "{col}"::text::double precision')
            cur.execute('RELEASE SAVEPOINT _widen')
            done += 1
        except Exception as e:
            cur.execute('ROLLBACK TO SAVEPOINT _widen')
            print(f"[migrate_pg] could not widen {sch}.{tbl}.{col} to DOUBLE PRECISION "
                  f"(will retry next start; it stays REAL meanwhile): {str(e).splitlines()[0]}")
    return done


def _prepare_schemas(conn, app_schema, shared_schema, verbose=True):
    """Ensure both schemas exist and the role can create in them.
    Returns False (after printing why) when a schema is unusable."""
    conn.autocommit = True
    cur = conn.cursor()
    try:
        cur.execute("SELECT current_user")
        pg_user = cur.fetchone()[0]
        if verbose:
            print(f"  Connected as PG role: {pg_user}")
        for sch in (app_schema, shared_schema):
            cur.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = %s", (sch,))
            row = cur.fetchone()
            if row:
                if verbose:
                    print(f"  Schema '{sch}' already exists (owner: {row[0]})")
                cur.execute("SELECT has_schema_privilege(current_user, %s, 'CREATE')", (sch,))
                if not cur.fetchone()[0]:
                    print(f"  ✗ Role '{pg_user}' lacks CREATE privilege on schema '{sch}'")
                    print("    Fix: connect as the DB owner and run:")
                    print(f"      GRANT ALL ON SCHEMA \"{sch}\" TO \"{pg_user}\";")
                    return False
            else:
                cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{sch}"')
                if verbose:
                    print(f"  Created schema '{sch}'")
        return True
    finally:
        cur.close()
        conn.autocommit = False


# Indexes that only repeated the first column(s) of another index or a UNIQUE
# constraint of the same table (every write kept them up to date for nothing).
_DROPPED_INDEXES = ('idx_audit_log_show_id', 'idx_asset_dashboards_slug', 'idx_sys_members_sys',
                    'idx_pdf_submissions_show', 'idx_perf_page_stats_date', 'idx_sld_show')


# The one place that decides "may this user use this app". The other apps read
# this view and never repeat the rule, so a later rule change needs no change
# in them. Raise the version with every change. A change may only ADD columns
# at the end: CREATE OR REPLACE refuses anything else, and a DROP would lose
# the GRANTs that the other apps' database roles have on the view.
_ACCESS_VIEW_VERSION = 1
_ACCESS_VIEW_SQL = """
CREATE OR REPLACE VIEW "{s}".app_access_check AS
SELECT x.app_key, x.user_id,
       CASE WHEN x.reason = 'ok' THEN 1 ELSE 0 END AS can_access,
       CASE WHEN x.reason = 'ok' AND x.app_admin = 1 THEN 1 ELSE 0 END AS is_admin,
       x.reason,
       x.must_change_password
  FROM (SELECT r.app_key, u.id AS user_id,
               COALESCE(u.is_app_admin, 0) AS app_admin,
               COALESCE(u.must_change_password, 0) AS must_change_password,
               CASE WHEN COALESCE(u.is_locked, 0) <> 0 THEN 'locked'
                    WHEN COALESCE(u.pending_approval, 0) <> 0 THEN 'pending'
                    WHEN COALESCE(u.is_app_user, 0) <> 1
                     AND COALESCE(u.is_app_admin, 0) <> 1 THEN 'not_app_user'
                    WHEN a.user_id IS NULL THEN 'no_access'
                    ELSE 'ok' END AS reason
          FROM "{s}".app_registry r
         CROSS JOIN "{s}".users u
          LEFT JOIN "{s}".app_access a ON a.app_key = r.app_key AND a.user_id = u.id) x
"""


def _ensure_access_view(conn, shared_schema, log_prefix):
    """Create or update shared.app_access_check. A catalog read only when the
    stored version is this one or newer (two servers with different releases
    can share one database: the older one must not put its rule back)."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT obj_description(to_regclass(%s), 'pg_class')",
                    (f'"{shared_schema}".app_access_check',))
        m = re.match(r'v(\d+)\b', cur.fetchone()[0] or '')
        if m and int(m.group(1)) >= _ACCESS_VIEW_VERSION:
            conn.commit()
            return
        cur.execute("SET LOCAL lock_timeout = '5s'")
        cur.execute(_ACCESS_VIEW_SQL.format(s=shared_schema))
        cur.execute(f'COMMENT ON VIEW "{shared_schema}".app_access_check IS %s',
                    (f'v{_ACCESS_VIEW_VERSION} - who may use which connected app. '
                     'Made by 321Theater (init_db.py), do not edit.',))
        conn.commit()
        print(f"{log_prefix} View app_access_check is at version {_ACCESS_VIEW_VERSION}")
    except Exception as e:
        conn.rollback()
        print(f"{log_prefix} View app_access_check not updated, the next start tries again: {e}")
    finally:
        cur.close()


def _drop_old_indexes(conn, app_schema, log_prefix):
    """Drop them where they still exist: each in its own transaction (one table
    lock at a time) with a short lock wait. A busy table is left for the next
    start. Only a catalog read when nothing is left to drop."""
    cur = conn.cursor()
    cur.execute('SELECT indexname FROM pg_indexes WHERE schemaname = %s AND indexname = ANY(%s)',
                (app_schema, list(_DROPPED_INDEXES)))
    names = [r[0] for r in cur.fetchall()]
    conn.commit()
    for name in names:
        try:
            cur.execute("SET LOCAL lock_timeout = '2s'")
            cur.execute(f'DROP INDEX IF EXISTS "{app_schema}".{name}')
            conn.commit()
            print(f"{log_prefix} Dropped redundant index {name}")
        except Exception as e:
            conn.rollback()
            print(f"{log_prefix} Index {name} not dropped, the next start tries again: {e}")


def _migrate(conn, app_schema, shared_schema, log_prefix):
    """Tables (PG_SCHEMA) then column migrations, committed. Returns True
    when every statement applied. Serialized across all workers/servers by a
    session-level advisory lock (see _MIGRATE_LOCK_KEY)."""
    cur = conn.cursor()
    cur.execute('SELECT pg_advisory_lock(%s)', (_MIGRATE_LOCK_KEY,))
    conn.commit()
    try:
        cur.execute("SELECT to_regclass(%s) IS NULL",
                    (f'"{app_schema}".show_labor_billable_items',))
        billable_is_new = cur.fetchone()[0]
        conn.commit()
        leftover = _apply_pg_schema(conn, app_schema, shared_schema)
        for stmt, err in leftover:
            first_line = stmt.splitlines()[0][:90]
            print(f"{log_prefix} statement still failing: {first_line}… → {err}")
        n = _apply_column_migrations(cur, app_schema, shared_schema,
                                     billable_is_new=billable_is_new)
        widened = _widen_real_columns(cur, app_schema, shared_schema)
        conn.commit()
        print(f"{log_prefix} Applied {n} pending column migration(s)")
        if widened:
            print(f"{log_prefix} Widened {widened} REAL (float4) column(s) to DOUBLE PRECISION")
        _ensure_access_view(conn, shared_schema, log_prefix)
        _drop_old_indexes(conn, app_schema, log_prefix)
    finally:
        try:
            conn.rollback()
            cur.execute('SELECT pg_advisory_unlock(%s)', (_MIGRATE_LOCK_KEY,))
            conn.commit()
        except Exception:
            pass   # closing the connection releases the lock anyway
        cur.close()
    return not leftover


def init_db_postgres(settings=None, seed=True):
    """
    Create/upgrade the PostgreSQL database. Creates two schema namespaces:
      - shared schema: user/auth tables (reusable across apps)
      - app schema:    theater-specific tables
    then applies the column migrations and (seed=True) seeds defaults into
    EMPTY tables only. Safe to run against an existing database.
    """
    settings = settings if settings is not None else db_adapter.read_db_settings()
    if not db_adapter.is_configured(settings):
        print(f"✗ PostgreSQL is not configured: set PG_HOST / PG_DBNAME / PG_USER / "
              f"PG_PASSWORD in {app_config.ENV_PATH} (see .env.example).")
        return False
    app_schema, shared_schema = db_adapter.schemas(settings)
    print(f"  app_schema={app_schema!r}, shared_schema={shared_schema!r}")
    print(f"  host={settings.get('pg_host')}, dbname={settings.get('pg_dbname')}, user={settings.get('pg_user')}")
    try:
        conn = db_adapter.raw_connect(settings, search_path=False)
    except Exception as e:
        print(f"✗ PostgreSQL connection failed: {e}")
        return False
    print("  Connected OK")
    try:
        if not _prepare_schemas(conn, app_schema, shared_schema):
            return False
        if not _migrate(conn, app_schema, shared_schema, ' '):
            print("✗ PostgreSQL init failed: some schema statements could not be applied")
            return False
    except Exception as e:
        print(f"✗ PostgreSQL init failed: {e}")
        return False
    finally:
        conn.close()

    if seed:
        db = db_adapter.connect(settings)
        try:
            created_admin = _seed_admin_user(db)
            _seed_app_settings(db, app_schema)
            _seed_form_data(db)
            _seed_schedule_meta_fields(db)
            _seed_job_positions(db)
            _seed_contacts(db)
            db.commit()
        except Exception as e:
            db.rollback()
            print(f"✗ Seeding failed: {e}")
            return False
        finally:
            db.close()
        if created_admin:
            print("✓ Admin account:   username=admin  password=admin123")
            print("⚠  Change the admin password after first login (you will be prompted)")
    print(f"✓ PostgreSQL ready — app schema: '{app_schema}', shared schema: '{shared_schema}'")
    return True


def migrate_db_postgres():
    """
    Apply schema migrations to the PostgreSQL database. Runs on every app
    startup: CREATE TABLE IF NOT EXISTS for new tables and ALTER TABLE …
    ADD COLUMN IF NOT EXISTS for new columns — idempotent, never seeds.

    Never raises — on error it prints a warning and returns so the app can
    still start against the existing schema.
    """
    settings = db_adapter.read_db_settings()
    if not db_adapter.is_configured(settings):
        print(f"[migrate_pg] PostgreSQL is not configured: set PG_HOST / PG_DBNAME / PG_USER / "
              f"PG_PASSWORD in {app_config.ENV_PATH} (see .env.example) — skipping migrations")
        return
    try:
        app_schema, shared_schema = db_adapter.schemas(settings)
        conn = db_adapter.raw_connect(settings, search_path=False)
    except Exception as e:
        print(f"[migrate_pg] Cannot connect to PostgreSQL: {e}")
        return
    try:
        _migrate(conn, app_schema, shared_schema, '[migrate_pg]')
    except Exception as e:
        print(f"[migrate_pg] Migration warning: {e}")
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def reset_postgres(settings=None):
    """DROP both schemas (all data) after an interactive YES confirmation."""
    settings = settings if settings is not None else db_adapter.read_db_settings()
    if not db_adapter.is_configured(settings):
        print(f"PostgreSQL is not configured: set PG_HOST / PG_DBNAME / PG_USER / PG_PASSWORD "
              f"in {app_config.ENV_PATH} (see .env.example)")
        return False
    app_schema, shared_schema = db_adapter.schemas(settings)
    confirm = input(f"This will DROP schemas '{app_schema}' and '{shared_schema}' and ALL their data. Type YES to confirm: ")
    if confirm != 'YES':
        print("Aborted.")
        return False
    conn = db_adapter.raw_connect(settings, search_path=False)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(f'DROP SCHEMA IF EXISTS "{app_schema}" CASCADE')
    cur.execute(f'DROP SCHEMA IF EXISTS "{shared_schema}" CASCADE')
    conn.close()
    print(f"✓ Dropped schemas '{app_schema}' and '{shared_schema}'")
    return True


if __name__ == '__main__':
    args = set(sys.argv[1:])
    if '--migrate' in args:
        migrate_db_postgres()
    elif args & {'--reset', '--reset-postgres'}:
        if reset_postgres():
            sys.exit(0 if init_db_postgres() else 1)
    elif not args or args <= {'--init-postgres'}:
        sys.exit(0 if init_db_postgres() else 1)
    else:
        print(__doc__)
        sys.exit(2)
