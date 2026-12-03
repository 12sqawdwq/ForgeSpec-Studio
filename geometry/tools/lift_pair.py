"""Compare nominal vertical travel at the two supports of the P18 shared-shaft lift."""

import argparse
import json
from decimal import Decimal


# mm per worm revolution, P/M. Handbook 6th ed., vol. 4, table 18-3-33
# (PDF p. 867); SWL10 and SWL15 share a printed column.
TRAVEL = {"2.5": ("1.0", "0.250"), "5": ("1.167", "0.292"),
          "10": ("1.565", "0.5"), "15": ("1.565", "0.5"),
          "20": ("1.5", "0.5"), "25": ("1.5", "0.5"), "35": ("1.5", "0.5")}


def signed_rate(value):
    try:
        model, ratio, rise = value.split(":")
        return Decimal(TRAVEL[model][{"P": 0, "M": 1}[ratio]]) * {"up": 1, "down": -1}[rise]
    except (KeyError, ValueError) as error:
        raise argparse.ArgumentTypeError("use SIZE:P|M:up|down, e.g. 2.5:P:up") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for side in ("left", "right"):
        parser.add_argument(side, type=signed_rate, help="SWL size:ratio:rise direction for the SAME positive shaft rotation")
    parser.add_argument("turns", type=int, help="signed whole revolutions of the synchronizing shaft")
    args = parser.parse_args()
    left, right = args.turns * args.left, args.turns * args.right
    print(json.dumps({"leftTravelMm": float(left), "rightTravelMm": float(right),
                      "rightMinusLeftMm": float(right - left), "nominalRatesMatch": args.left == args.right}))
