"""Fetch the complete public ECB table without sending any catalog information."""

import math
import time
from datetime import date
from http.client import HTTPException
from threading import Lock
from urllib.request import urlopen
from xml.etree import ElementTree

SOURCE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


def read_rates():
    with urlopen(SOURCE, timeout=4) as response:
        xml = ElementTree.fromstring(response.read(65536))
    day = xml.find(".//{*}Cube[@time]")
    if day is None:
        raise ValueError("Missing ECB observation date")
    rates = {r.attrib["currency"]: float(r.attrib["rate"]) for r in day}
    if not rates or any(v <= 0 or not math.isfinite(v) for v in rates.values()):
        raise ValueError("Invalid reference rates")
    return {"date": date.fromisoformat(day.attrib["time"]).isoformat(), "rates": rates}


class ExchangeRates:
    """Keep the last successful quote during outages. Never block the library request."""

    def __init__(self):
        self.lock = Lock()
        self.quote = None
        self.refresh_at = 0

    def get(self):
        with self.lock:
            now = time.monotonic()
            if now >= self.refresh_at:
                try:
                    self.quote = read_rates()
                except (OSError, HTTPException, ValueError, KeyError, ElementTree.ParseError):
                    self.refresh_at = now + 900
                else:
                    self.refresh_at = now + 6 * 3600
            return self.quote
