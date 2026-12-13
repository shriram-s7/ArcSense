"""ArcSense configuration. Every engineering constant lives here with its source,
so reviewers can check (and change) each assumption in one place."""

# ---- Study area -----------------------------------------------------------
DISTRICT_NAME = "Dharmapuri"
# Fallback bounding box (south, west, north, east) if the district boundary
# cannot be resolved from OSM. Covers Dharmapuri district, Tamil Nadu.
FALLBACK_BBOX = (11.80, 77.55, 12.60, 78.70)

# OSM road classes screened (rural high-speed network)
HIGHWAY_CLASSES = ["motorway", "trunk", "primary", "secondary"]

# ---- Geometry ---------------------------------------------------------------
RESAMPLE_M = 5.0            # spacing of resampled points along each road (m)
HEADING_SIGMA_M = 25.0      # Gaussian smoothing of heading (m); chosen on synthetic arcs
CURVE_ENTER_RADIUS_M = 1500 # a point is "curved" when its radius is below this
MERGE_GAP_M = 40.0          # same-direction curved stretches closer than this are one curve
MIN_DEFLECTION_DEG = 6.0    # TxDOT GPS method: curves under 6 deg rarely need signs
MAX_REPORT_RADIUS_M = 1000  # curves flatter than this are not analysed further

# ---- Curve design speed (IRC:73 / IRC:38 horizontal curve design) ----------
# V = sqrt(127 * R * (e + f)), V in km/h, R in m
FRICTION_F = 0.15           # design lateral friction factor (IRC)
E_MAX_PLAIN = 0.07          # max superelevation, plain/rolling terrain (IRC)
E_MAX_HILL = 0.10           # max superelevation, hill roads not snow-bound (IRC)
HILL_TERRAIN_SLOPE = 0.25   # IRC terrain class: cross slope > 25% = mountainous
MAX_SAFE_SPEED = 120.0

# ---- Driver speed model ------------------------------------------------------
# Desired (free) speed = legal limit for cars (M1) under MoRTH S.O. 1522(E),
# 6 Apr 2018: 100 km/h on 4-lane+ divided roads, 70 km/h on other roads.
# NOTE: Madras High Court quashed this notification for Tamil Nadu; the value is
# used as a transparent, adjustable assumption. OSM maxspeed tags override it.
DESIRED_SPEED_DIVIDED = 100.0
DESIRED_SPEED_OTHER = 70.0
OVERSPEED_SCENARIOS = [0, 10, 20]   # km/h above the limit, shown as scenarios

# Tangent acceleration / deceleration of the 85th-percentile driver
# (FHWA-RD-99-171 / IHSDM speed-profile model uses 0.54 m/s^2 accel and
# 1.00 m/s^2 decel; field studies report 0.2-1.18 m/s^2 accel - Altamira 2014)
ACCEL_MS2 = 0.54

# Braking needed before the curve: AASHTO design deceleration 3.4 m/s^2,
# adjusted for road grade.
BRAKE_DECEL_MS2 = 3.4
G = 9.81

# ---- Risk grading: Lamm et al. design-consistency Criterion I ---------------
# |V85 - Vd| <= 10 good, 10-20 fair, > 20 poor (km/h)
LAMM_GOOD = 10.0
LAMM_FAIR = 20.0

# ---- Outputs -----------------------------------------------------------------
PROFILE_BEFORE_M = 800      # length of approach shown in each curve's speed chart
PROFILE_AFTER_M = 200
