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
# FIND PEOPLE MENTIONED IN MESSAGE
# ==========================================

def find_name_matches(message):

    text = " ".join(message.casefold().split())

    full_name_matches = []
    partial_name_matches = {}

    for _, row in df.iterrows():

        person_id = row["Person_ID"]

        name = str(row.get("Name", "")).strip()
        nickname = str(row.get("Nickname", "")).strip()

        if name.lower() == "nan":
            continue

        normalized_name = " ".join(name.casefold().split())

        normalized_nickname = " ".join(
            nickname.casefold().split()
        ) if nickname.lower() != "nan" else ""

        # Check whether the complete name appears
        name_pattern = (
            r"(?<!\w)" +
            re.escape(normalized_name) +
            r"(?!\w)"
        )

        if re.search(name_pattern, text):

            full_name_matches.append(row)
            continue

        # Check first name when full name is not provided
        first_name = normalized_name.split()[0]

        first_pattern = (
            r"(?<!\w)" +
            re.escape(first_name) +
            r"(?!\w)"
        )

        first_name_found = re.search(
            first_pattern,
            text
        )

        # Check nickname
        nickname_found = False

        if normalized_nickname:

            nickname_pattern = (
                r"(?<!\w)" +
                re.escape(normalized_nickname) +
                r"(?!\w)"
            )

            nickname_found = re.search(
                nickname_pattern,
                text
            )

        if first_name_found or nickname_found:

            partial_name_matches[str(person_id)] = row

    # Prefer an explicitly mentioned full name
    if full_name_matches:
        return full_name_matches

    return list(partial_name_matches.values())

    text = message.casefold()

    matches = []

    for _, row in df.iterrows():

        name = str(row.get("Name", "")).strip()

        nickname = str(
            row.get("Nickname", "")
        ).strip()

        for candidate in [name, nickname]:

            if not candidate or candidate.casefold() == "nan":
                continue

            pattern = (
                r"(?<!\w)"
                + re.escape(candidate.casefold())
                + r"(?!\w)"
            )

            if re.search(pattern, text):

                matches.append(row)

                break

    if not matches:
        return []

    # Prefer the longest matching name/nickname phrase.
    longest_length = max(
        len(str(row["Name"]))
        for row in matches
    )

    # Keep candidates matching the most specific name.
    best = []

    for row in matches:

        name = str(row["Name"]).strip()

        if len(name) == longest_length:
            best.append(row)

    return best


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
        # HANDLE PENDING NAME CLARIFICATION
        # ==================================

        pending = session.get(
            "pending_people", []
        )

        if pending:

            selected = None

            choice = message.strip().casefold()

            # User chooses 1, 2, etc.
            if choice.isdigit():

                number = int(choice)

                if 1 <= number <= len(pending):

                    selected = pending[number - 1]

            # User responds with a name.
            if selected is None:

                matching = [
                    person for person in pending
                    if choice == person["name"].casefold()
                    or choice == person["name"].split()[0].casefold()
                ]

                if len(matching) == 1:

                    selected = matching[0]

            if selected:

                session.pop("pending_people", None)

                parsed = {
                    "intent": "birthday_search",
                    "entities": {
                        "person_id": selected["person_id"]
                    }
                }

                data_answer = execute(parsed, df)

                answer = generate_response(
                    message=message,
                    intent="birthday_search",
                    data_answer=data_answer
                )

                return jsonify({
                    "answer": answer,
                    "reply": answer,
                    "nlu_source": "Gemini",
                    "clarification_resolved": True
                })

            # User has not identified one person.
            names = "\n".join(
                f"{i + 1}. {p['name']} ({p['relationship']})"
                for i, p in enumerate(pending)
            )

            clarification = generate_response(
                message=message,
                intent="clarification",
                data_answer=(
                    "The user must select one person from "
                    "these available records:\n" + names
                    + "\nAsk the user to select a number or full name."
                )
            )

            return jsonify({
                "answer": clarification,
                "reply": clarification,
                "nlu_source": "Gemini"
            })

        # ==================================
        # GEMINI NLU
        # ==================================

        parsed = parse_with_llm(message, df)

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

        if len(name_matches) > 1:

            pending = []

            for _, row in pd.DataFrame(name_matches).iterrows():

                person_id = row["Person_ID"]

                if hasattr(person_id, "item"):
                    person_id = person_id.item()

                pending.append({
                    "person_id": person_id,
                    "name": str(row["Name"]),
                    "relationship": str(
                        row.get("Relationship", "")
                    )
                })

            session["pending_people"] = pending

            names = "\n".join(
                f"{i + 1}. {p['name']} ({p['relationship']})"
                for i, p in enumerate(pending)
            )

            answer = generate_response(
                message=message,
                intent="clarification",
                data_answer=(
                    "Multiple people match the user's name.\n"
                    + names
                    + "\nAsk which person the user means. "
                    "Do not choose one."
                )
            )

            return jsonify({
                "answer": answer,
                "reply": answer,
                "nlu_source": "Gemini",
                "clarification_required": True
            })

        # If exactly one matching name is found,
        # use its verified database ID.
        if len(name_matches) == 1:

            matched_id = name_matches[0]["Person_ID"]

            if hasattr(matched_id, "item"):
                matched_id = matched_id.item()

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
                str(entities["relationship"]).casefold()
            ]

            if len(matches) > 1:

                pending = []

                for _, row in matches.iterrows():

                    person_id = row["Person_ID"]

                    if hasattr(person_id, "item"):
                        person_id = person_id.item()

                    pending.append({
                        "person_id": person_id,
                        "name": str(row["Name"]),
                        "relationship": str(
                            row["Relationship"]
                        )
                    })

                session["pending_people"] = pending

                names = "\n".join(
                    f"{i + 1}. {p['name']}"
                    for i, p in enumerate(pending)
                )

                answer = generate_response(
                    message=message,
                    intent="clarification",
                    data_answer=(
                        "Multiple people match this relationship:\n"
                        + names
                        + "\nAsk the user which person they mean."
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

        return jsonify({
            "answer": answer,
            "reply": answer,
            "debug": parsed,
            "state": state,
            "nlu_source": "Gemini"
        })

    except Exception as error:

        print("\nCHAT ERROR:", error)

        return jsonify({
            "answer": (
                "I'm having trouble processing your request "
                "right now. Please try again. 😊"
            ),
            "reply": (
                "I'm having trouble processing your request "
                "right now. Please try again. 😊"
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
        "ok": True
    })


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        debug=True
    )