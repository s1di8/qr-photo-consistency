QR Photo Consistency Validator (V0)

A lightweight Python script, standard library only, that checks the consistency between QR metadata and the visual context of a photo: dominant HEX colors, a road flag, Object + Modifier weather/condition codes, and hour ranges that wrap past midnight.

Note: This script checks logical consistency between QR metadata and photo conditions. It is not proof of image authenticity.

QR Format (V0)

With the default HEX_COUNT = 3, the QR string has 8 fields:

<device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Example:

SmGHf|#0F0D0C|#B5622A|#485655|R1|DRK|02122026|2045
Field
Meaning
device_code
Must exist in DEVICE_MAP
hex_1..hex_3
Dominant colors of the photo, as #RRGGBB
R1 / R0
Road visible / not visible
weather
Object + Modifier code (see below)
DDMMYYYY
A real calendar date
HHMM
24-hour time

Key Features in V0

• Configurable color slots (HEX_COUNT): the number of HEX fields is adjustable (default 3). Each HEX is matched against what is left of the photo's color pool, so one bad HEX only nulls itself instead of invalidating the other slots.
• HSV color mapping (colorsys): colors are classified as black (K), white (W), gray (X), orange (O), yellow (Y), red (R), green (G) or blue (B).
• Object + Modifier weather codes: a base code plus a modifier, e.g. DRK (dark) + R (room) = DRKR.
• Indoor exemption (INDOOR_WEATHER): indoor codes such as DRKR skip the outdoor hour-window check.
• Midnight-crossing hour ranges: ranges such as (18, 5) cover 18:00 through 05:59.
• Per-field result: every field that fails is reported as "null", so you can see exactly what did not match.

Color codes

Code
Color
Rule (summary)
K
Black
largest channel below 50
W
White
all channels at least 200 and nearly equal
X
Gray
channel spread below 20
O
Orange
hue 12 to 45 degrees, enough saturation
Y
Yellow
hue 45 to 70 degrees, enough saturation
R / G / B
Red / Green / Blue
strongest channel wins; ties give "null"

All thresholds are heuristics and are defined at the top of validator_qr.py.

Weather codes

Group
Codes
Bright / warm
CLR Clear, SP Scorching heat
Dark / night / indoor
DRK Dark, DRKR Dark indoor (room), DRKN Night rain, DRKTM Night thunderstorm
Cloudy / foggy
CLD Cloudy, CLDB Heavy overcast, CLFG Foggy, SK Dense smoke (thicker than fog)
Rain & wind
RN Rain, RNZ Drizzle, RNYX Windy rain, RNZX Rainstorm, RNWT Rain and snow
Extreme / other
RVC Volcanic ash rain, RFRN Acid rain, STM Thunderstorm, WT Snow

Usage

Run the built-in quick tests with Python 3.9+:

python validator_qr.py

Example caller

Save this as run_check.py next to validator_qr.py and run python run_check.py:

from validator_qr import check_qr_photo


def main() -> None:
    qr_string = "SmGHf|#0F0D0C|#B5622A|#485655|R1|DRK|02122026|2045"

    result = check_qr_photo(
        qr_raw=qr_string,
        photo_rgb=("K", "O", "X"),
        photo_weather="DRK",
        photo_lighting="DARK",
        photo_road=True,
        photo_hour_range=(18, 5),
    )

    print("Consistent:", result["consistent"])
    print("Label:", result["label"])
    print("Details:", result["detail"])


if __name__ == "__main__":
    main()

Expected output:

Consistent: True
Label: CONSISTENT
Details: {'device': 'SmGHf', 'hex_1': 'K', 'hex_2': 'O', 'hex_3': 'X', 'road': 'R1', 'weather': 'DRK', 'date': '02122026', 'timestamp': '2045'}

Parameters of check_qr_photo

Parameter
Description
qr_raw
The QR string
photo_rgb
Exactly HEX_COUNT color codes of the photo, in any order. A different length raises ValueError
photo_weather
Weather code from photo analysis
photo_lighting
"BRIGHT", "DIM" or "DARK"
photo_road
True / False, or None to skip the road check
photo_hour_range
Plausible hour window, e.g. (6, 17) for day, (18, 5) for night

Result

Label
Meaning
CONSISTENT
Every field matches the photo
DATA_ANOMALY
At least one field is "null"; see detail
BROKEN_FORMAT
Wrong number of fields

Known Limitations

• The QR is plain text, so anyone who knows the format can write a QR that matches an edited photo. This is a consistency filter, not a forgery detector.
• Colors are compared by code only (for example any two reds match), not by color distance.
• Color thresholds and weather/lighting rules are heuristics and need tuning on real photos.
• The photo-side inputs (photo_rgb, photo_weather, photo_lighting, photo_road) must come from real image analysis; this script does not analyze images itself.

Versioning

V0 (Baseline): locked as the reference implementation with the 8-field format (HEX_COUNT = 3), HSV color mapping, per-HEX pool matching, and Object + Modifier weather rules.
