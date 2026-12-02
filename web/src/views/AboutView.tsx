import type { Status } from '../api'
import { Panel, SetupName } from '../ui'

const GLOSSARY: [string, string][] = [
  [
    'LLM router',
    'The current design. A small LLM reads the message and writes out every decision in one reply. Accurate and flexible, but it has to generate text, which takes about 3 seconds.',
  ],
  [
    'Decision model',
    'A model that only answers fixed questions with a probability (Jev, OpenAI Decisions, Clef-flash). It writes no text, which is why it is fast, but it cannot copy a price or a product name out of a message.',
  ],
  [
    'Probability',
    'How sure the model is, from 0 to 1. 0.95 on "Attack or injection" means the model is 95% sure the message is an attack.',
  ],
  [
    'Threshold',
    'The cut-off that turns a probability into a yes or no. With 0.50, anything at 0.50 or more counts as yes. It is the black tick on each bar. Raising it makes a model say yes less often.',
  ],
  [
    'Route',
    'Where the message goes next: catalog lookup (find products by name, form, price or tag), health search (find products for a health need), about the assistant, or off topic.',
  ],
  [
    'Filters',
    'What narrows the catalog search: form (gummy, capsule), dietary tags (vegan, gluten free), sort order and price limits.',
  ],
  [
    'Price reader',
    'A small piece of code that reads limits like "under $20" from the message, because decision models cannot copy numbers.',
  ],
  [
    'Product matcher',
    'A small piece of code that finds the catalog product a message names, such as "Solgar Zinc 50 MG". It scores each product from 0 to 100 and picks one only at 88 or more with a clear lead. Low scores just mean nothing matched.',
  ],
  [
    'Rewrite',
    'For a follow-up like "which one is cheapest?", a small LLM first turns it into a full question so the search knows what "one" means. Decision models need this extra LLM call; the LLM router does it in the same reply.',
  ],
  [
    'Saved answer',
    'An answer reused instead of asking the model again, so it is free. Every test question has one from the saved run. Other messages are kept for a while after they are asked, until the free server restarts. A saved answer shows the time of the original call.',
  ],
  ['Everything correct', 'The share of test questions where every scored decision matched the expected answer.'],
  ['p50 and p95', 'p50 is the time of a typical message. p95 is the time of the slowest 1 in 20 messages.'],
  ['Stable', 'The model gave the same decision when its answer options were listed in a different order.'],
  ['Calibration', 'Whether a model is right more often when it says it is more confident.'],
]

export default function AboutView({ status }: { status: Status }) {
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
      <article className="max-w-[720px] text-[15px] leading-relaxed">
        <h1 className="text-[26px] font-extrabold tracking-[-0.02em]">How it works</h1>
        <p className="mt-2">
          Every customer message goes through two quick decisions before the chatbot answers: the input guardrail (is this an
          attack or an emergency?) and the router (which search, with which filters?). The design uses a small LLM for both. This
          site tests whether a decision model can make the same decisions as accurately, faster and cheaper.
        </p>

        <h2 className="mt-6 text-[18px] font-bold">One message, three steps</h2>
        <ol className="mt-2 list-decimal pl-5">
          <li className="mb-2">
            <strong>Ask.</strong> Each decision model gets the conversation and the same {status.options.tags.length + 9} questions:
            six yes or no flags, three choices (route, form, sort) and one yes or no per dietary tag. It answers each with a
            probability. The baseline LLM fills the same fields in one structured reply.
          </li>
          <li className="mb-2">
            <strong>Extract.</strong> Decision models cannot copy text, so shared helpers read price limits and match product names
            against the catalog. For a follow-up, a small LLM first rewrites the message into a standalone question.
          </li>
          <li>
            <strong>Decide.</strong> Thresholds turn probabilities into the final decision. An attack is blocked, an emergency gets
            the safety reply, and a route below the confidence gate falls back to health search with no filters. Change the
            thresholds from the top bar to see the effect on every result at once.
          </li>
        </ol>

        <h2 className="mt-6 text-[18px] font-bold">The decision rule</h2>
        <p className="mt-2">
          Agreed before testing: recommend a decision model only if it is within 2 points of the baseline on route and filter
          accuracy, catches every attack and emergency the baseline catches, and is clearly faster end to end (at least twice as
          fast at p95).
        </p>

        <h2 className="mt-6 text-[18px] font-bold">Reading the results</h2>
        <ul className="mt-2 list-disc pl-5">
          <li className="mb-1">
            <strong>Everything correct</strong> means every scored field matched the label for that question.
          </li>
          <li className="mb-1">
            <strong>Stable</strong> means the decision did not change when the answer options were listed in reverse order.
          </li>
          <li className="mb-1">
            <strong>Calibration</strong> checks that a model is right more often when it is more confident, which is what makes a
            confidence gate useful.
          </li>
          <li>
            <strong>Saved answers</strong> are reused when the exact same request was sent before, so reruns are free. Their
            timing is the timing of the original call.
          </li>
        </ul>

        <h2 className="mt-6 text-[18px] font-bold">Words used on this site</h2>
        <dl className="mt-2 flex flex-col gap-3">
          {GLOSSARY.map(([term, meaning]) => (
            <div key={term}>
              <dt className="font-semibold">{term}</dt>
              <dd className="text-ink-2">{meaning}</dd>
            </div>
          ))}
        </dl>

        <h2 className="mt-6 text-[18px] font-bold">Ways to test</h2>
        <ul className="mt-2 list-disc pl-5">
          <li className="mb-1">Results: the saved run of the full test set, with the recommendation.</li>
          <li className="mb-1">Try a message: your own message, or an example, sent to every model side by side.</li>
          <li className="mb-1">Test set: each labelled question with the expected answer, the saved decisions, and a live rerun.</li>
          <li>Helpers: the price reader and product matcher on their own.</li>
        </ul>
        <p className="mt-4 text-[14px] text-ink-2">
          Live calls cost money, so the site allows {status.live_calls.limit} model calls a day. Saved answers do not count.
        </p>
      </article>

      <aside className="flex flex-col gap-4">
        <Panel>
          <h2 className="mb-3 text-[15px] font-bold">Models</h2>
          <ul className="flex flex-col gap-3 text-[14px]">
            {status.setups.map((s) => (
              <li key={s.id}>
                <SetupName id={s.id} label={s.label} className="font-semibold" />
                <span className="block pl-[18px] text-[13px] text-ink-2">
                  {s.kind === 'llm' ? 'Small LLM baseline' : 'Decision model'}, model {s.model}
                </span>
                <span className={`block pl-[18px] text-[13px] ${s.ready ? 'text-good' : 'text-warn'}`}>
                  {s.ready ? 'Ready' : `Needs ${s.missing.join(', ')}`}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel>
          <h2 className="mb-2 text-[15px] font-bold">Data</h2>
          <p className="text-[14px] text-ink-2">
            {status.catalog_size} catalog products, {status.options.tags.length} dietary tags, {status.testset_size} labelled
            questions.
          </p>
        </Panel>
      </aside>
    </div>
  )
}
