import os
import time
import re

from dotenv import load_dotenv
from google import genai
from google.genai import types


# ==========================================
# ENVIRONMENT VARIABLES
# ==========================================

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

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
# GEMINI CLIENT
# ==========================================

def get_client():

    if not API_KEY:
        raise ValueError(
            "GEMINI_API_KEY is missing from .env"
        )

    return genai.Client(api_key=API_KEY)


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

                if code in [400, 401, 403]:
                    raise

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

                if code in [429, 500, 502, 503, 504] or code is None:

                    if attempt < 2:

                        wait_time = 2 ** attempt

                        print(
                            f"Retrying in {wait_time} seconds..."
                        )

                        time.sleep(wait_time)

                        continue

                break

    raise RuntimeError(
        "All configured Gemini models failed. "
        f"Last error: {last_error}"
    )


# ==========================================
# GENERATE NATURAL RESPONSE
# ==========================================

def generate_response(
    message,
    intent,
    data_answer=None
):

    client = get_client()

    if data_answer is not None:

        prompt = f"""
You are a friendly AI Birthday Assistant.

USER QUESTION:
{message}

DETECTED INTENT:
{intent}

VERIFIED INFORMATION FROM THE BIRTHDAY DATABASE:
{data_answer}

YOUR TASK:

1. Explain the database result naturally and politely.
2. Be friendly and conversational.
3. Preserve all names, dates and locations exactly.
4. Do not change birthday dates.
5. Do not invent additional people or information.
6. If no matching records were found, explain politely.
7. Never claim information that is not in the database.
8. You may use a suitable emoji.
9. Do not return JSON.

Generate a helpful response.
"""

    else:

        prompt = f"""
You are a friendly AI Birthday Assistant.

USER MESSAGE:
{message}

DETECTED INTENT:
{intent}

YOUR TASK:

1. Respond warmly to greetings.
2. Answer casual conversation politely.
3. Explain your birthday assistant capabilities when asked.
4. Help users understand how to ask birthday questions.
5. Keep responses friendly and reasonably short.
6. Do not invent birthday information.
7. If the question is unrelated to birthdays,
   politely explain that your main purpose is birthday assistance.
8. You are allowed to have natural conversations.
9. Do not return JSON.

Generate a normal conversational response.
"""

    config = types.GenerateContentConfig(

        temperature=0.3,

        max_output_tokens=200

    )

    response = generate_with_fallback(
        client,
        prompt,
        config
    )

    answer = response.text.strip()

    print("\n========== GEMINI RESPONSE ==========")
    print("User:", message)
    print("Intent:", intent)
    print("Response:", answer)
    print("=====================================\n")

    return answer