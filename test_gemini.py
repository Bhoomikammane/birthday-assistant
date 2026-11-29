from llm_nlu import get_client, MODEL

print("Connecting to Gemini...")

try:

    client = get_client()

    response = client.models.generate_content(
        model=MODEL,
        contents="Say hello in one friendly sentence."
    )

    print("\nGEMINI CONNECTION SUCCESSFUL!")

    print("Model:", MODEL)

    print("Response:", response.text)

except Exception as error:

    print("\nGEMINI CONNECTION FAILED!")

    print("Error:", error)