"""Numbers we may cite, and where each one was read.

Every entry was read on the page named in `url` on 4 December 2026. Nothing goes in an
opener, an email or the README unless it is in here or it came out of our own scan output.
The opener rule check in outreach.py uses this list, so adding a number here is a decision,
not a typo.
"""

from __future__ import annotations

from dataclasses import dataclass

CARTTRACE = "https://generalmachines.ai/research/carttrace-100k/"
CHECKLIST = "https://www.machinecommerce.co/blog/what-shopping-agents-actually-need"
GET_IN = "https://arxiv.org/abs/2610.17378"  # cited by CartTrace note 8, not read by us


@dataclass(frozen=True)
class Fact:
    number: str  # exactly as we would write it
    claim: str  # what the number means, in our own words
    url: str
    quote: str  # the words on the page, so a reader can find it


FACTS: tuple[Fact, ...] = (
    Fact("37.5%", "share of agent journeys that fail at reading product facts", CARTTRACE,
         "reading product facts fails in 37.5% of journeys"),
    Fact("28.9%", "share that fail at clarifying what the shopper wants", CARTTRACE,
         "clarifying the shopper's needs in 28.9%"),
    Fact("46.8%", "how often the agent skipped the product page on Shopify stores", CARTTRACE,
         "how often the agent skipped the product page ran from 20.5% on Medusa to 46.8% on Shopify"),
    Fact("20.5%", "the same figure on Medusa, the low end", CARTTRACE,
         "ran from 20.5% on Medusa to 46.8% on Shopify"),
    Fact("68.7%", "the agent's overall success rate across the journeys", CARTTRACE,
         "The agent succeeds on 68.7% of its journeys"),
    Fact("101,416", "journeys in the dataset", CARTTRACE,
         "101,416 journeys by one open-weight agent across 1,044 stand-in stores"),
    Fact("1,044", "stand-in stores in the dataset", CARTTRACE,
         "across 1,044 stand-in stores in 25 product categories"),
    Fact("4,419 of 7,655", "satisfiable tasks refused without opening a product page", CARTTRACE,
         "it refused 4,419 of 7,655 satisfiable tasks without opening a product page"),
    Fact("7.9%", "satisfiable journeys the agent gave up on", CARTTRACE,
         "7.9% of satisfiable journeys end with it refusing"),
    Fact("27.4%", "give-up rate when the named product is out of stock", CARTTRACE,
         "on substitute tasks ... the rate is 27.4%"),
    Fact("one in five", "live merchant home pages unreadable to a declared agent", CARTTRACE,
         "about one merchant home page in five was unreadable to a declared agent"),
)

# Figures we deliberately do not use.
#   "18.9%" - the block rate often quoted from Get In, Decide, Prove. The CartTrace note we
#   read says "about one merchant home page in five" and we have not read the paper itself,
#   so we quote the words we read and name the paper as its source.
NOT_CITED = {"18.9%": "not read on a page we fetched; CartTrace note 8 says 'about one in five'"}

ALLOWED_NUMBERS = frozenset(f.number for f in FACTS)


def fact_for(number: str) -> Fact | None:
    for f in FACTS:
        if f.number == number:
            return f
    return None
