import { FC } from 'react';

const TOPICS = [
    {
        title: 'Fees',
        questions: [
            'What is the total fee for Computer Systems Engineering?',
            'BS Computer Science ki fees kitni hai?'
        ]
    },
    {
        title: 'Admission',
        questions: ['How is merit calculated for engineering?', 'Entrance test mein kya aata hai?']
    },
    {
        title: 'Student life',
        questions: ['What attendance do I need for final exams?', 'Hostel ke rules kya hain?']
    },
    {
        title: 'Notices and contacts',
        questions: ['Which scholarships were announced recently?', 'Admission office ka phone number kya hai?']
    }
];

const Welcome: FC<{ onAsk: (question: string) => void }> = ({ onAsk }) => (
    <div className="py-8 sm:py-14">
        <h1 className="max-w-xl text-balance text-3xl font-bold leading-tight sm:text-4xl">
            Ask about studying at UET Peshawar
        </h1>
        <p className="mt-3 max-w-xl text-ink/80">
            Answers come from the official prospectus and the university website, with links so you can check
            them. Ask in English, Urdu or Roman Urdu.
        </p>
        <div className="mt-10 grid gap-8 sm:grid-cols-2 sm:gap-6">
            {TOPICS.map(({ title, questions }) => (
                <section key={title}>
                    <h2 className="border-b-2 border-copper pb-2 font-bold">{title}</h2>
                    <ul>
                        {questions.map((question) => (
                            <li key={question} className="border-b border-steel">
                                <button
                                    type="button"
                                    onClick={() => onAsk(question)}
                                    className="w-full py-3 text-left hover:text-copper-dark hover:underline"
                                >
                                    {question}
                                </button>
                            </li>
                        ))}
                    </ul>
                </section>
            ))}
        </div>
    </div>
);

export default Welcome;
