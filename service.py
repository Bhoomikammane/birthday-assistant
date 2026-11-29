from datetime import date, timedelta
import calendar


# =====================================
# GET BIRTHDAY FACTS
# =====================================

def execute(parsed, df):

    intent = parsed["intent"]
    entities = parsed.get("entities", {})

    work = df.copy()

    today = date.today()

    # ---------------------------------
    # PERSON FILTER
    # ---------------------------------

    if "person_id" in entities:

        work = work[
            work["Person_ID"].astype(str)
            == str(entities["person_id"])
        ]

    # ---------------------------------
    # RELATIONSHIP FILTER
    # ---------------------------------

    if "relationship" in entities:

        work = work[
            work["Relationship"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.casefold()
            ==
            str(entities["relationship"]).strip().casefold()
        ]

    # ---------------------------------
    # PLACE FILTER
    # ---------------------------------

    if "place" in entities:

        work = work[
            work["Place_of_Stay"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.casefold()
            ==
            str(entities["place"]).strip().casefold()
        ]

    # ---------------------------------
    # MONTH FILTER
    # ---------------------------------

    month = entities.get("month")

    if month:

        month_number = None

        for i in range(1, 13):

            if calendar.month_name[i].casefold() == month.casefold():
                month_number = i
                break

        if month_number:

            work = work[
                work["DOB"].dt.month == month_number
            ]

    # ---------------------------------
    # TOMORROW FILTER
    # ---------------------------------

    if entities.get("date", "").casefold() == "tomorrow":

        tomorrow = today + timedelta(days=1)

        work = work[
            (work["DOB"].dt.month == tomorrow.month)
            &
            (work["DOB"].dt.day == tomorrow.day)
        ]

    # ---------------------------------
    # PERSON PLACE
    # ---------------------------------

    if intent == "person_place":

        if work.empty:
            return "No matching person was found."

        return "\n".join(
            f"{row['Name']} stays in {row['Place_of_Stay']}."
            for _, row in work.iterrows()
        )

    # ---------------------------------
    # COUNT BIRTHDAYS
    # ---------------------------------

    if intent == "count_birthdays":

        return (
            f"There are {len(work)} matching birthday records."
        )

    # ---------------------------------
    # UPCOMING BIRTHDAYS
    # ---------------------------------

    if intent == "upcoming_birthdays":

        def days_until(row):

            try:

                candidate = date(
                    today.year,
                    row["DOB"].month,
                    row["DOB"].day
                )

            except ValueError:

                candidate = date(today.year, 2, 28)

            if candidate < today:

                try:

                    candidate = date(
                        today.year + 1,
                        row["DOB"].month,
                        row["DOB"].day
                    )

                except ValueError:

                    candidate = date(today.year + 1, 2, 28)

            return (candidate - today).days

        work = work.copy()

        work["_days"] = work.apply(
            days_until,
            axis=1
        )

        work = work[
            (work["_days"] >= 0)
            &
            (work["_days"] <= 30)
        ]

        work = work.sort_values("_days")

    # ---------------------------------
    # BIRTHDAY RESULTS
    # ---------------------------------

    if work.empty:

        return "No matching birthday records were found."

    results = []

    for _, row in work.iterrows():

        results.append(
            f"Name: {row['Name']}, "
            f"Birthday: {row['DOB'].strftime('%d %B %Y')}, "
            f"Relationship: {row['Relationship']}"
        )

    return "\n".join(results)