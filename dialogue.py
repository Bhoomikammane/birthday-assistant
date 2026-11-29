def enrich_with_context(parsed, state):

    entities = parsed.setdefault("entities", {})

    if parsed["intent"] in [
        "birthday_search",
        "count_birthdays",
        "upcoming_birthdays"
    ]:

        for key in ["month", "relationship"]:

            if key not in entities and key in state:

                entities[key] = state[key]

    return parsed


def update_state(parsed, state):

    entities = parsed.get("entities", {})

    if parsed["intent"] != "unknown":

        for key in [
            "month",
            "relationship",
            "person_name",
            "person_id"
        ]:

            if key in entities:

                state[key] = entities[key]

    return state