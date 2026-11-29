from gemini_response import generate_response

print("Testing Gemini conversational responses...\n")

try:

    answer = generate_response(
        message="Hi",
        intent="greeting"
    )

    print("GEMINI RESPONSE:")
    print(answer)

except Exception as error:

    print("GEMINI ERROR:")
    print(error)
    