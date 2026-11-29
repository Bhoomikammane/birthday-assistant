from flask import Flask, render_template, request, jsonify, session
import pandas as pd
import os
import re

from dotenv import load_dotenv

from llm_nlu import parse_with_llm
from gemini_response import generate_response
from service import execute
from dialogue import enrich_with_context, update_state


# ==========================================
# LOAD ENVIRONMENT VARIABLES
# ==========================================

load_dotenv()


# ==========================================
# FLASK APPLICATION
# ==========================================

app = Flask(__name__)

app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "birthday-assistant-v5-development-key"
)


# ==========================================
# LOAD EXCEL DATASET
# ==========================================

df = pd.read_excel("data/people.xlsx")

df["DOB"] = pd.to_datetime(
    df["DOB"],
    errors="coerce"
)


# ==========================================
# HOME PAGE
# ==========================================

@app.route("/")
def index():

    return render_template("index.html")


# ==========================================
# NORMALIZE TEXT
# ==========================================

def normalize_text(value):

    return " ".join(
        str(value).strip().casefold().split()
    )


# ==========================================
# FIND PEOPLE MENTIONED IN MESSAGE
# ==========================================

def find_name_matches(message):

    text = normalize_text(message)

    full_name_matches = []
    partial_name_matches = {}

    for _, row in df.iterrows():

        person_id = row["Person_ID"]

        name = str(
            row.get("Name", "")
        ).strip()

        nickname = str(
            row.get("Nickname", "")
        ).strip()

        if not name or name.casefold() == "nan":
            continue

        normalized_name = normalize_text(name)

        normalized_nickname = normalize_text(nickname)

        if normalized_nickname == "nan":
            normalized_nickname = ""

        # Check complete name
        name_pattern = (
            r"(?<!\w)"
            + re.escape(normalized_name)
            + r"(?!\w)"
        )

        if re.search(name_pattern, text):

            full_name_matches.append(row)

            continue

        # Check first name
        first_name = normalized_name.split()[0]

        first_pattern = (
            r"(?<!\w)"
            + re.escape(first_name)
            + r"(?!\w)"
        )

        first_name_found = re.search(
            first_pattern,
            text
        )

        # Check nickname
        nickname_found = False

        if normalized_nickname:

            nickname_pattern = (
                r"(?<!\w)"
                + re.escape(normalized_nickname)
                + r"(?!\w)"
            )

            nickname_found = re.search(
                nickname_pattern,
                text
            )

        if first_name_found or nickname_found:

            partial_name_matches[str(person_id)] = row

    # Prefer explicitly mentioned full names
    if full_name_matches:

        return full_name_matches

    return list(partial_name_matches.values())


# ==========================================
# CONVERT PERSON ID
# ==========================================

def clean_person_id(person_id):

    if hasattr(person_id, "item"):

        person_id = person_id.item()

    return person_id


# ==========================================
# CREATE PENDING PEOPLE LIST
# ==========================================

def create_pending_people(matches):

    pending = []

    for _, row in pd.DataFrame(matches).iterrows():

        pending.append({

            "person_id": clean_person_id(
                row["Person_ID"]
            ),

            "name": str(
                row["Name"]
            ),

            "relationship": str(
                row.get("Relationship", "")
            )

        })

    return pending


# ==========================================
# FORMAT CLARIFICATION LIST
# ==========================================

def format_pending_people(pending):

    names = []

    for index, person in enumerate(pending):

        names.append(
            f"{index + 1}. {person['name']} "
            f"({person['relationship']})"
        )

    return "\n".join(names)


# ==========================================
# GREETING DETECTION
# ==========================================

def is_greeting_message(message):

    patterns = [

        r"^(hi|hello|hey)[!. ]*$",

        r"^hi there[!. ]*$",

        r"^hello there[!. ]*$",

        r"^good morning[!. ]*$",

        r"^good afternoon[!. ]*$",

        r"^good evening[!. ]*$",

        r"^how are you[?.! ]*$",

        r"^thanks[!. ]*$",

        r"^thank you[!. ]*$",

        r"^thank you so much[!. ]*$"

    ]

    text = message.strip().casefold()

    return any(
        re.match(pattern, text)
        for pattern in patterns
    )


# ==========================================
# CHECK GREETING / SMALL TALK
# ==========================================

def handle_greeting(message, pending=False):

    answer = generate_response(

        message=message,

        intent="greeting"

    )

    return jsonify({

        "answer": answer,

        "reply": answer,

        "nlu_source": "Gemini",

        "pending_clarification": pending

    })


# ==========================================
# CHAT API
# ==========================================

@app.route("/chat", methods=["POST"])
def chat():

    try:

        message = request.json.get(
            "message", ""
        ).strip()

        if not message:

            return jsonify({

                "answer": "Please enter a question! 😊",

                "reply": "Please enter a question! 😊"

            })

        state = session.get(
            "dialogue_state", {}
        )


        # ==================================
        # CHECK PENDING CLARIFICATION
        # ==================================

        pending = session.get(
            "pending_people", []
        )


        # ==================================
        # IMPORTANT:
        # HANDLE GREETINGS BEFORE SELECTION
        # ==================================

        if is_greeting_message(message):

            return handle_greeting(
                message,
                pending=bool(pending)
            )


        # ==================================
        # HANDLE PENDING NAME CLARIFICATION
        # ==================================

        if pending:

            selected = None

            choice = message.strip().casefold()


            # ----------------------------------
            # NUMERIC SELECTION
            # ----------------------------------

            if choice.isdigit():

                number = int(choice)

                if 1 <= number <= len(pending):

                    selected = pending[number - 1]


            # ----------------------------------
            # FULL NAME SELECTION
            # ----------------------------------

            if selected is None:

                matching = [

                    person

                    for person in pending

                    if choice == normalize_text(
                        person["name"]
                    )

                ]

                if len(matching) == 1:

                    selected = matching[0]


            # ----------------------------------
            # FIRST NAME SELECTION
            # ----------------------------------

            if selected is None:

                matching = [

                    person

                    for person in pending

                    if choice == normalize_text(
                        person["name"]
                    ).split()[0]

                ]

                if len(matching) == 1:

                    selected = matching[0]


            # ----------------------------------
            # PERSON SELECTED SUCCESSFULLY
            # ----------------------------------

            if selected:

                session.pop(
                    "pending_people",
                    None
                )

                parsed = {

                    "intent": "birthday_search",

                    "entities": {

                        "person_id": selected["person_id"]

                    }

                }

                data_answer = execute(
                    parsed,
                    df
                )

                answer = generate_response(

                    message=(
                        f"Tell me about "
                        f"{selected['name']}'s birthday."
                    ),

                    intent="birthday_search",

                    data_answer=data_answer

                )

                return jsonify({

                    "answer": answer,

                    "reply": answer,

                    "nlu_source": "Gemini",

                    "clarification_resolved": True

                })


            # ----------------------------------
            # INVALID OR AMBIGUOUS SELECTION
            # ----------------------------------

            names = format_pending_people(pending)

            clarification = generate_response(

                message=message,

                intent="clarification",

                data_answer=(

                    "The user has not clearly selected "
                    "one person.\n\n"

                    "Available people:\n"

                    + names

                    + "\n\nAsk the user to select a valid "
                    "number or provide the complete name. "
                    "Do not select anyone automatically."

                )

            )

            return jsonify({

                "answer": clarification,

                "reply": clarification,

                "nlu_source": "Gemini",

                "clarification_required": True

            })


        # ==================================
        # GEMINI NLU
        # ==================================

        parsed = parse_with_llm(
            message,
            df
        )

        intent = parsed["intent"]

        entities = parsed["entities"]


        # ==================================
        # GREETING / SMALL TALK / HELP
        # ==================================

        if intent in [

            "greeting",

            "small_talk",

            "help",

            "unknown"

        ]:

            answer = generate_response(

                message=message,

                intent=intent

            )

            return jsonify({

                "answer": answer,

                "reply": answer,

                "nlu_source": "Gemini"

            })


        # ==================================
        # DUPLICATE NAME DETECTION
        # ==================================

        name_matches = find_name_matches(message)


        # ----------------------------------
        # MULTIPLE PEOPLE WITH SAME NAME
        # ----------------------------------

        if len(name_matches) > 1:

            pending = create_pending_people(
                name_matches
            )

            session["pending_people"] = pending

            names = format_pending_people(
                pending
            )

            answer = generate_response(

                message=message,

                intent="clarification",

                data_answer=(

                    "Multiple people match the "
                    "user's name.\n\n"

                    + names

                    + "\n\nAsk the user which person "
                    "they mean. Request a number or "
                    "full name. Do not choose one."

                )

            )

            return jsonify({

                "answer": answer,

                "reply": answer,

                "nlu_source": "Gemini",

                "clarification_required": True

            })


        # ----------------------------------
        # ONLY ONE PERSON MATCHED
        # ----------------------------------

        if len(name_matches) == 1:

            matched_id = clean_person_id(
                name_matches[0]["Person_ID"]
            )

            entities["person_id"] = matched_id


        # ==================================
        # RELATIONSHIP AMBIGUITY
        # ==================================

        if (

            "relationship" in entities

            and "person_id" not in entities

        ):

            matches = df[

                df["Relationship"]

                .fillna("")

                .astype(str)

                .str.casefold()

                ==

                str(
                    entities["relationship"]
                ).casefold()

            ]


            if len(matches) > 1:

                pending = create_pending_people(
                    matches.to_dict("records")
                )

                session["pending_people"] = pending

                names = format_pending_people(
                    pending
                )

                answer = generate_response(

                    message=message,

                    intent="clarification",

                    data_answer=(

                        "Multiple people match "
                        "this relationship:\n\n"

                        + names

                        + "\n\nAsk the user which "
                        "person they mean."

                    )

                )

                return jsonify({

                    "answer": answer,

                    "reply": answer,

                    "nlu_source": "Gemini",

                    "clarification_required": True

                })


        # ==================================
        # DIALOGUE CONTEXT
        # ==================================

        parsed = enrich_with_context(

            parsed,

            state

        )


        # ==================================
        # EXECUTE EXCEL QUERY
        # ==================================

        data_answer = execute(

            parsed,

            df

        )


        # ==================================
        # GEMINI RESPONSE GENERATION
        # ==================================

        answer = generate_response(

            message=message,

            intent=intent,

            data_answer=data_answer

        )


        # ==================================
        # UPDATE DIALOGUE STATE
        # ==================================

        state = update_state(

            parsed,

            state

        )

        session["dialogue_state"] = state


        # ==================================
        # RETURN RESPONSE
        # ==================================

        return jsonify({

            "answer": answer,

            "reply": answer,

            "debug": parsed,

            "state": state,

            "nlu_source": "Gemini"

        })


    # ======================================
    # ERROR HANDLING
    # ======================================

    except Exception as error:

        print("\nCHAT ERROR:", error)

        return jsonify({

            "answer": (

                "I'm having trouble processing "
                "your request right now. "
                "Please try again. 😊"

            ),

            "reply": (

                "I'm having trouble processing "
                "your request right now. "
                "Please try again. 😊"

            ),

            "error": str(error)

        }), 500


# ==========================================
# RESET CONVERSATION
# ==========================================

@app.route("/reset", methods=["POST"])
def reset():

    session.clear()

    return jsonify({

        "message": "Conversation reset successfully! 🎂",

        "answer": "Conversation reset successfully! 🎂",

        "ok": True

    })


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(

        debug=True

    )