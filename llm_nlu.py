import os
import json
import calendar
import time
import re
import pandas as pd

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel
from typing import Literal


load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.1-flash-lite"
)

FALLBACK_MODELS = [
    model.strip()
    for model in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-2.5-flash-lite,gemini-3.5-flash-lite"
    ).split(",")
    if model.strip()
]


# ==========================================
# STRUCTURED OUTPUT
# ==========================================

class BirthdayQuery(BaseModel):

    intent: Literal[
        "greeting",
        "small_talk",
        "help",
        "birthday_search",
        "count_birthdays",
        "upcoming_birthdays",
        "person_place",
        "list_people",
        "unknown"
    ]

    person_name: str = ""
    relationship: str = ""
    month: str = ""
    relative_date: str = ""
    relative_month: str = ""


# ==========================================
# GEMINI CLIENT
# ==========================================

def get_client():

    if not GEMINI_API_KEY:
        raise ValueError(
            "GEMINI_API_KEY is missing from .env"
        )

    return genai.Client(api_key=GEMINI_API_KEY)


# ==========================================
# ERROR HANDLING
# ==========================================

def get_error_code(error):

    code = getattr(error, "code", None)

    if code is None:
        code = getattr(error, "status_code", None)

    if code is not None:
        try:
            return int(code)
        except (ValueError, TypeError):
            pass

    match = re.search(
        r"\b(400|401|403|404|429|500|502|503|504)\b",
        str(error)
    )

    return int(match.group(1)) if match else None


def generate_with_fallback(client, prompt, config):

    models = list(dict.fromkeys(
        [MODEL] + FALLBACK_MODELS
    ))

    last_error = None

    for model in models:

        print(f"Trying Gemini model: {model}")

        for attempt in range(3):

            try:

                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=config
                )

                if not response.text:
                    raise ValueError(
                        "Gemini returned an empty response."
                    )

                print(f"Successful model: {model}")

                return response

            except Exception as error:

                last_error = error
                code = get_error_code(error)
                error_text = str(error).lower()

                print(
                    f"Gemini error on {model}: {error}"
                )

                # Do not retry an invalid API key.
                if code in [400, 401, 403]:
                    raise

                # A daily quota limit cannot be fixed by waiting.
                if code == 429 and any(
                    word in error_text
                    for word in [
                        "per day",
                        "perday",
                        "daily",
                        "quota exceeded"
                    ]
                ):

                    raise RuntimeError(
                        "Gemini daily quota exhausted. "
                        "Please try again after your quota resets."
                    ) from error

                # Retry temporary errors.
                if code in [429, 500, 502, 503, 504] or code is None:

                    if attempt < 2:

                        wait_time = 2 ** attempt

                        print(
                            f"Retrying in {wait_time} seconds..."
                        )

                        time.sleep(wait_time)

                        continue

                # Try the next available model.
                break

    raise RuntimeError(
        "All configured Gemini models failed. "
        f"Last error: {last_error}"
    )


# ==========================================
# NORMALIZE PERSON NAME
# ==========================================

def normalize_text(value):

    return " ".join(
        str(value).strip().casefold().split()
    )


def resolve_person(person_name, people):

    if not person_name:
        return []

    search_name = normalize_text(person_name)

    matches = []

    for _, row in people.iterrows():

        actual_name = normalize_text(
            row.get("Name", "")
        )

        nickname = normalize_text(
            row.get("Nickname", "")
        )

        if (
            search_name == actual_name
            or (
                nickname
                and nickname != "nan"
                and search_name == nickname
            )
        ):

            matches.append(row["Person_ID"])

    return matches


# ==========================================
# GEMINI NLU
# ==========================================

def parse_with_llm(message, people):

    client = get_client()

    names = (
        people["Name"]
        .dropna()
        .astype(str)
        .unique()
        .tolist()
    )

    nicknames = []

    if "Nickname" in people.columns:

        nicknames = (
            people["Nickname"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

    relationships = []

    if "Relationship" in people.columns:

        relationships = (
            people["Relationship"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

    prompt = f"""
You are the intelligent conversation understanding engine
for a Birthday Assistant.

Understand the user's message and return structured JSON.

AVAILABLE PEOPLE:
{json.dumps(names, ensure_ascii=False)}

AVAILABLE NICKNAMES:
{json.dumps(nicknames, ensure_ascii=False)}

AVAILABLE RELATIONSHIPS:
{json.dumps(relationships, ensure_ascii=False)}

ALLOWED INTENTS:

greeting:
User says hi, hello, good morning, etc.

small_talk:
User asks how are you, says thanks, goodbye,
or makes casual conversation.

help:
User asks what you can do or how to use the assistant.

birthday_search:
User asks about a person's birthday or birthdays
matching a relationship, date or month.

count_birthdays:
User asks how many birthdays exist.

upcoming_birthdays:
User asks about upcoming birthdays.

person_place:
User asks where a person lives or stays.

list_people:
User asks to list people belonging to a relationship.

unknown:
Question is unrelated or cannot be understood.

EXTRACTION RULES:

1. Identify names only from available people or nicknames.
2. Use exact full names from the available people.
3. Identify relationships from available relationships.
4. Identify the month if mentioned.
5. Identify relative dates such as today or tomorrow.
6. Identify relative month expressions such as next month.
7. Never invent names, dates, birthdays or places.
8. Never answer factual birthday questions.
9. Only understand intent and extract entities.
10. For greetings and small talk, do not invent entities.
11. If an entity is missing, return an empty string.

EXAMPLES:

User: Hi
Intent: greeting

User: How are you?
Intent: small_talk

User: What can you do?
Intent: help

User: When is Rahul Patil's birthday?
Intent: birthday_search
Person name: Rahul Patil

User: How many birthdays are in October?
Intent: count_birthdays
Month: October

User: Any birthdays tomorrow?
Intent: birthday_search
Relative date: tomorrow

User: What are the upcoming birthdays?
Intent: upcoming_birthdays

User: Where does Rahul stay?
Intent: person_place
Person name: Rahul Patil

USER MESSAGE:
{message}
"""

    config = types.GenerateContentConfig(

        temperature=0.1,

        response_mime_type="application/json",

        response_schema=BirthdayQuery,

        max_output_tokens=500

    )

    response = generate_with_fallback(
        client,
        prompt,
        config
    )

    result = json.loads(response.text)

    intent = result["intent"]

    person_name = result.get(
        "person_name", ""
    ).strip()

    relationship = result.get(
        "relationship", ""
    ).strip()

    month_name = result.get(
        "month", ""
    ).strip()

    relative_date = result.get(
        "relative_date", ""
    ).strip().lower()

    relative_month = result.get(
        "relative_month", ""
    ).strip().lower()

    entities = {}

    if person_name:

        matching_ids = resolve_person(
            person_name,
            people
        )

        entities["person_name"] = person_name

        if len(matching_ids) == 1:

            entities["person_id"] = matching_ids[0]

        elif len(matching_ids) > 1:

            entities["matching_person_ids"] = matching_ids

    if relationship:

        entities["relationship"] = relationship

    if month_name:

        month_lookup = {
            name.casefold(): number
            for number, name in enumerate(calendar.month_name)
            if name
        }

        month_number = month_lookup.get(
            month_name.casefold()
        )

        if month_number:
            entities["month"] = month_number

    if relative_date:
        entities["relative_date"] = relative_date

    if relative_month:
        entities["relative_month"] = relative_month

    parsed = {
        "intent": intent,
        "entities": entities
    }

    print("\n========== GEMINI NLU ==========")
    print("User message:", message)
    print("Parsed result:", parsed)
    print("================================\n")

    return parsed