"""Ask the chatbot known questions and check the answers.

Each case: questions (the last one is checked, earlier ones are chat history),
patterns that must all appear in the answer, and whether a source is expected.
Update the expected values when the files in data/ change.
"""
import re
import sys
import time

from google.genai import errors, types

from main import answer_question

NO_ANSWER = r"don.t have|do not have|not (available|mentioned|provided|included|specified)|no information|nahi|sorry|apolog|نہیں"

CASES = [
    # Fees (PDF pages 84-85). Semesters 1 and 2 are paid in two instalments.
    (["What is the 1st semester fee for Chemical Engineering on open merit?"], [r"93,?500"], True),
    (["Electrical Engineering Peshawar ki 2nd semester ki fee kitni hai?"], [r"85,?000"], True),
    (["What is the 3rd semester fee of Computer Systems Engineering on open merit?"], [r"102,?850"], True),
    (["Mechatronics 6th semester fee on open merit?"], [r"85,?000"], True),
    (["What is the total fee for Electronics Engineering in Abbottabad?"], [r"546,?306"], True),
    (["Data Science ke 5th semester ki fees batao, open merit Peshawar"], [r"113,?135"], True),
    (["Total fee for Computer Systems Engineering, open merit and self-finance?"],
     [r"open merit[^\n]{0,90}773,?934", r"(self.finance|non.subsidi[sz]ed)[^\n]{0,90}1,?729,?969"], True),
    (["What is the total fee for Architecture on open merit?"], [r"995,?828"], True),
    (["Total fee for Electrical Engineering in Bannu?"], [r"546,?306", r"(?s)\A(?!.*1,?456,?816)"], True),
    (["Total fee of Mechanical Engineering on self-finance?"], [r"1,?456,?816"], True),
    (["BS Mathematics ki total fees kitni hai?"], [r"546,?306"], True),
    (["What is the 3rd semester fee for Civil Engineering Peshawar, open merit?", "And the 7th semester?"],
     [r"124,?449"], True),
    (["Mining Engineering 3rd semester fee?", "aur 4th semester ki?"], [r"85,?000"], True),
    (["Civil Engineering Peshawar self-finance 1st semester fee?"], [r"209,?000"], True),
    (["How much does the fee increase every year?"], [r"10\s*(%|percent)"], True),
    (["If I cancel admission on the 12th day of classes, how much fee is refunded?"], [r"80\s*%"], True),
    # Admission and merit
    (["How is the merit calculated for engineering admission?"], [r"10\s*%", r"40\s*%", r"50\s*%"], True),
    (["How is merit calculated for BS Computer Science?"], [r"40\s*%", r"60\s*%"], True),
    (["Engineering mein admission ke liye minimum kitne marks chahiye?"], [r"60\s*(%|percent|fisad)"], True),
    (["Is there negative marking in the entrance test?"], [r"\bno\b|\bnot\b"], True),
    (["Entrance test mein physics ke kitne MCQs hote hain?"], [r"40"], True),
    (["Hafiz-e-Quran ko kitne extra marks milte hain?"], [r"20|twenty|bees"], True),
    (["What does migration from another university cost?"], [r"800,?000"], True),
    # Rules and general information
    (["What attendance is required to sit the final exam?"], [r"75\s*%"], True),
    (["What satellite campuses does UET Peshawar have?"], [r"Nowshera", r"Bannu", r"Abb?ott?abad"], True),
    (["How much extra do foreign students on self finance pay?"], [r"15,?000"], True),
    (["حافظ قرآن کو کتنے اضافی نمبر ملتے ہیں؟"], [r"20|۲۰|بیس", r"[\u0600-\u06FF]{3}"], True),
    # Website: contacts, people, notices (update the notice questions when the website changes)
    (["Admission office ka phone number kya hai?"], [r"9216784"], True),
    (["What is the registrar's email?"], [r"registrar@uetpeshawar\.edu\.pk"], True),
    (["Who is the vice chancellor of UET Peshawar?"], [r"Sadiq"], True),
    (["Dr. Amaad Khalil kaun hain?"], [r"Computer Systems", r"lecturer"], True),
    (["What is Dr. Zakira Inayat's email address?"], [r"zakirainayat@uetpeshawar\.edu\.pk"], True),
    (["How do I generate my exam card for the final exam?"], [r"SAP", r"Exam Card"], True),
    (["What was the last date to pay outstanding dues for Fall 2026?"], [r"(December 0?7|0?7(th)? December)"], True),
    (["When is the walk-in interview for visiting faculty in Mechanical Engineering for Spring 2027?"],
     [r"(January 0?7|0?7(th)? January)", r"10"], True),
    (["Which diplomas does the Gems and Jewellery Centre offer?"], [r"Gemology", r"Lapidary"], True),
    (["Re-checking of answer book ka form kahan se milega?"], [r"https://\S+\.pdf"], True),
    (["Mujhe hostel complaint form chahiye"], [r"Hostel-Complaint-form\.pdf"], True),
    (["Which scholarships were announced recently?"], [r"Kohat", r"Zakat|Merit"], True),
    (["Is the first semester 2nd fee instalment deadline for Fall 2026 still open?"], [r"passed|\bno\b|closed"], True),
    (["Which program is offered at the Kohat campus?"], [r"Electrical"], True),
    (["What is Dr. Amaad Khalil's mobile number?"], [NO_ANSWER], None),
    # Must not invent an answer
    (["What is the capital gains tax rate in Japan?"], [NO_ANSWER], False),
    (["Does UET Peshawar offer MBBS, and what is its fee?"], [NO_ANSWER + r"|does not|doesn.t"], None),
    (["What is the hostel WiFi password?"], [r"(?s)\A(?!.*asd@)"], None),
    (["Arslan ke kitne bhai hain?"], [NO_ANSWER], False),
    # Greeting
    (["Assalam o alaikum"], [r"."], False),
]


def ask(questions: list[str]) -> tuple[dict, float]:
    history = []
    for question in questions:
        start = time.time()
        response = answer_question(question, history)
        history += [
            types.Content(role="user", parts=[types.Part.from_text(text=question)]),
            types.Content(role="model", parts=[types.Part.from_text(text=response["answer"])]),
        ]
    return response, time.time() - start


def check(case) -> bool:
    questions, patterns, needs_source = case
    for attempt in range(3):
        try:
            response, seconds = ask(questions)
            break
        except errors.APIError as e:
            if e.code != 429 or attempt == 2:
                print(f"ERROR {questions[-1]}\n      {e.code} {e.message[:200]}\n", flush=True)
                return False
            time.sleep(40)
    ok = all(re.search(p, response["answer"], re.I) for p in patterns)
    if needs_source is not None:
        ok = ok and bool(response["sources"]) == needs_source
    sources = ", ".join(f"{s['source']} p{s['page']}" for s in response["sources"]) or "none"
    answer = " / ".join(response["answer"].splitlines())
    print(f"{'PASS' if ok else 'FAIL'}  {' -> '.join(questions)}  ({seconds:.1f}s)\n"
          f"      {answer}\n      Sources: {sources}\n", flush=True)
    return ok


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    results = []
    for case in CASES:
        started = time.time()
        results.append(check(case))
        # Free tier allows 15 answers per minute
        time.sleep(max(0, 4.5 * len(case[0]) - (time.time() - started)))
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)
