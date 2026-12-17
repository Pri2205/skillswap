"""
characters.py  -  Profile characters (20)
Har character ki image:  Static/characters/<id>.png
"""

CHARACTERS = [
    {"id": "mickeymouse",    "name": "Mickey Mouse", "traits": ["Optimistic", "Friendly", "Fun"]},
    {"id": "tom",       "name": "Tom",          "traits": ["Determined", "Lazy", "Frustrated"]},
    {"id": "jerry",     "name": "Jerry",        "traits": ["Playful", "Clever", "Resourceful"]},
    {"id": "shinchan",  "name": "Shinchan",     "traits": ["Cute", "Caring", "Witty"]},
    {"id": "pikachu",   "name": "Pikachu",      "traits": ["Courageous", "Affectionate", "Playful"]},
    {"id": "tweety",    "name": "Tweety",       "traits": ["Cunning", "Adorable", "Observant"]},
    {"id": "pooh",      "name": "Pooh",         "traits": ["Gentle", "Thoughtful", "Easy going"]},
    {"id": "dora",      "name": "Dora",         "traits": ["Adventurous", "Curious", "Helpful"]},
    {"id": "henrry",     "name": "Henrry",        "traits": ["Rebellious", "Impatient", "Imaginative"]},
    {"id": "doraemon",  "name": "Doraemon",     "traits": ["Supportive", "Patient", "Inventive"]},
    {"id": "nobita",    "name": "Nobita",       "traits": ["Lazy", "Sensitive", "Daydreamer"]},
    {"id": "matsuzaka", "name": "Matsuzaka",    "traits": ["Glamorous", "Ambitious", "Iconic"]},
    {"id": "masha",     "name": "Masha",        "traits": ["Independent", "Brave", "Lively"]},
    {"id": "raven",     "name": "Raven",        "traits": ["Sarcastic", "Introvert", "Composed"]},
    {"id": "jhaplu",    "name": "Jhaplu",       "traits": ["Mischievous", "Loud", "Cheeky"]},
    {"id": "minions",    "name": "Minion",       "traits": ["Clumsy", "Hilarious", "Expressive"]},
    {"id": "mrbean",     "name": "Mr. Bean",        "traits": ["Resourceful", "Adventurous", "Determined"]},
    {"id": "olaf",      "name": "Olaf",         "traits": ["Jolly", "Emotional", "Curious"]},
    {"id": "loisgriffin",      "name": "Lois Griffin", "traits": ["Sensible", "Responsible", "Assertive"]},
    {"id": "psyduck",   "name": "Psyduck",      "traits": ["Confused", "Endearing", "Overwhelming"]},
]

CHARACTER_IDS = {c["id"] for c in CHARACTERS}