"""Synthetic 'world': employees, vendors, places. Every name here is invented.

Seeded and deterministic. Nothing in this module is imported by the product (src/claimlens).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

FIRST = [
    "Aarav",
    "Diya",
    "Vihaan",
    "Ananya",
    "Ishaan",
    "Meera",
    "Kabir",
    "Saanvi",
    "Arjun",
    "Nila",
    "Rohan",
    "Kavya",
    "Dev",
    "Tara",
    "Aditi",
    "Varun",
    "Lakshmi",
    "Nikhil",
    "Pooja",
    "Siddharth",
    "Hari",
    "Revathi",
    "Farhan",
    "Gauri",
    "Joseph",
    "Priya",
    "Manoj",
    "Sneha",
    "Imran",
    "Divya",
]
LAST = [
    "Iyer",
    "Nair",
    "Sharma",
    "Reddy",
    "Menon",
    "Pillai",
    "Rao",
    "Gupta",
    "Krishnan",
    "Das",
    "Varghese",
    "Patel",
    "Bose",
    "Kulkarni",
    "Shetty",
    "Joshi",
    "Chandran",
    "Khan",
    "Mathew",
    "Sen",
]

GRADES = ["E1", "E2", "E3", "M1", "M2"]
GRADE_WEIGHTS = [30, 30, 20, 12, 8]

STATE_CODES = {
    "Tamil Nadu": "33",
    "Karnataka": "29",
    "Kerala": "32",
    "Maharashtra": "27",
    "Telangana": "36",
    "Delhi": "07",
    "West Bengal": "19",
}
CITIES = {
    "Chennai": "Tamil Nadu",
    "Coimbatore": "Tamil Nadu",
    "Bengaluru": "Karnataka",
    "Kochi": "Kerala",
    "Mumbai": "Maharashtra",
    "Pune": "Maharashtra",
    "Hyderabad": "Telangana",
    "New Delhi": "Delhi",
    "Kolkata": "West Bengal",
}

AIRPORTS = {
    "Chennai": "Chennai International Airport T1",
    "Bengaluru": "Kempegowda Intl Airport T2",
    "Kochi": "Cochin International Airport",
    "Mumbai": "Mumbai Airport T2",
    "Hyderabad": "Rajiv Gandhi Intl Airport",
    "New Delhi": "IGI Airport T3",
    "Kolkata": "Kolkata Airport",
    "Pune": "Pune Airport",
    "Coimbatore": "Coimbatore Airport",
}
STATIONS = {
    "Chennai": "Chennai Central Railway Station",
    "Bengaluru": "KSR Bengaluru City Rly Stn",
    "Kochi": "Ernakulam Junction Railway Station",
    "Mumbai": "Mumbai CSMT Station",
    "Hyderabad": "Secunderabad Railway Station",
    "New Delhi": "New Delhi Railway Station",
    "Kolkata": "Howrah Railway Station",
    "Pune": "Pune Junction",
    "Coimbatore": "Coimbatore Junction",
}
LOCAL_SPOTS = {
    "Chennai": [
        "Anna Nagar 2nd Ave",
        "T Nagar Bus Depot",
        "OMR Tech Park Gate 2",
        "Mylapore Tank",
        "Guindy Industrial Estate",
    ],
    "Coimbatore": ["RS Puram", "Gandhipuram Bus Stand", "Tidel Park Coimbatore", "Peelamedu"],
    "Bengaluru": [
        "Koramangala 5th Block",
        "Indiranagar 100ft Rd",
        "MG Road Metro",
        "Whitefield ITPL Gate",
        "Manyata Tech Park",
    ],
    "Kochi": ["Kakkanad Infopark", "MG Road Kochi", "Edappally Junction", "Marine Drive"],
    "Mumbai": ["Bandra West", "Andheri East MIDC", "Lower Parel Station Rd", "Powai Hiranandani"],
    "Pune": ["Hinjewadi Phase 1", "Koregaon Park", "Baner Road", "Magarpatta City"],
    "Hyderabad": ["Hitech City", "Gachibowli DLF", "Banjara Hills Rd 12", "Madhapur"],
    "New Delhi": ["Connaught Place", "Nehru Place", "Saket District Centre", "Aerocity"],
    "Kolkata": ["Salt Lake Sector V", "Park Street", "New Town Action Area 1", "Esplanade"],
}

RESTAURANTS = [
    "Saffron Leaf Kitchen",
    "Udupi Grand Tiffins",
    "Coastal Curry Co.",
    "The Filter Coffee House",
    "Biryani Junction",
    "Green Bowl Cafe",
    "Malabar Spice Route",
    "Annapoorna Bhavan",
    "Tandoor Tales",
    "Chettinad Courtyard",
    "Monsoon Kitchen",
    "Little Idli Co.",
]
CAB_VENDORS = ["ZipRide Mobility Pvt Ltd", "MetroCabs", "QuickGo Taxi Services", "CityHop Rides"]
HOTELS = [
    "Hotel Lotus Residency",
    "Grand Banyan Inn",
    "The Teakwood Suites",
    "Seashell Bay Hotel",
    "Hotel Silver Oak",
    "Palmgrove Business Hotel",
]
TRAIN_ISSUER = "RailConnect e-Ticketing Services"

DISHES = [
    ("Masala Dosa", 90, 160),
    ("Idli Vada", 60, 110),
    ("Veg Thali", 180, 320),
    ("Paneer Butter Masala", 220, 340),
    ("Chicken Biryani", 240, 380),
    ("Butter Naan", 40, 70),
    ("Filter Coffee", 30, 60),
    ("Fresh Lime Soda", 60, 110),
    ("Fish Curry Meals", 260, 420),
    ("Gobi Manchurian", 160, 240),
    ("Curd Rice", 90, 140),
    ("Gulab Jamun", 60, 110),
    ("Mutton Pepper Fry", 320, 460),
    ("Veg Fried Rice", 170, 250),
    ("Mineral Water", 20, 40),
    ("Parotta (2)", 50, 90),
]
ALCOHOL = [
    ("Premium Lager 650ml", 260, 380),
    ("House Red Wine (glass)", 380, 560),
    ("Whisky 60ml", 320, 520),
    ("Rum & Cola", 280, 420),
    ("Vodka Cocktail", 380, 600),
]

TRAIN_CLASSES = {
    "SL": "Sleeper (SL)",
    "3E": "AC 3 Economy (3E)",
    "3A": "AC 3 Tier (3A)",
    "2A": "AC 2 Tier (2A)",
    "CC": "AC Chair Car (CC)",
    "1A": "First AC (1A)",
    "EC": "Exec. Chair Car (EC)",
}
TRAIN_FARE = {
    "SL": (380, 650),
    "3E": (900, 1300),
    "3A": (1100, 1700),
    "2A": (1600, 2500),
    "CC": (700, 1300),
    "1A": (2800, 5600),
    "EC": (1800, 3200),
}
TRAINS = [
    ("12007", "Shatabdi Exp"),
    ("12623", "Trivandrum Mail"),
    ("12657", "Bangalore Mail"),
    ("12951", "Rajdhani Exp"),
    ("16525", "Island Exp"),
    ("12163", "Dadar Express"),
    ("12839", "Howrah Mail"),
    ("22691", "Rajdhani Exp"),
]


@dataclass(frozen=True)
class Employee:
    employee_id: str
    name: str
    grade: str
    home_city: str


def make_employees(rng: random.Random, n: int = 400) -> list[Employee]:
    cities = list(CITIES)
    out = []
    for i in range(n):
        out.append(
            Employee(
                employee_id=f"EMP-{1001 + i}",
                name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                grade=rng.choices(GRADES, GRADE_WEIGHTS)[0],
                home_city=rng.choice(cities),
            )
        )
    return out
