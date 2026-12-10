# HeatShift: a multi-agent assistant for heat-safe outdoor work scheduling (UAE)
 
HeatShift helps a site supervisor plan a day of outdoor work safely in the UAE summer. The supervisor describes the site, the crew and the tasks in plain language. A team of agents turns that into a schedule that respects the midday work break, the hourly heat risk and the rules for workers who are new to the heat. The plan changes when the crew, the tasks or the weather change, and nothing is sent out until the supervisor approves it.
 
This project was built for the "Design and Development of an Agentic AI Application" assignment (LLM course, THA 3).

 
## 1. The problem
 
Every summer the UAE bans outdoor work in direct sun from 12:30 PM to 3:00 PM between 15 June and 15 September. Companies that break the rule can be fined per worker. The midday break is only the minimum, though. A supervisor still has to decide every day:
 
- which jobs happen in the cooler morning hours, and in what order (some jobs cannot start before others finish)
- what to do when it is humid and the heat index is dangerous even outside the banned hours
- how much heat exposure a worker who is new to the heat is allowed on the first days
- how to change the plan when a worker is added, a task changes or the forecast gets worse
- how to show that the rules were followed
 
Today most supervisors do this on paper or in a spreadsheet, and it is hard to redo every time something changes.
 
## 2. What HeatShift does
 
1. The supervisor types a description of the day, for example the date, the city, how many workers are on site (and how many are new), and the tasks with their hours, workers needed and how heavy they are.
2. The system asks follow-up questions if something important is missing.
3. It loads the weather forecast, works out the heat risk for each hour, and builds an hour-by-hour plan.
4. A compliance agent checks the plan against a knowledge base of heat-safety rules (with cited sources). If the plan breaks a rule, it is rejected and sent back with constraints, and the scheduler builds a better one.
5. The supervisor reviews the plan and approves it, or rejects it with feedback that changes the next plan.
6. Only after approval does the system write the schedule document and send the alert to the crew leads (alerts are mocked).
7. If the forecast, the crew or the tasks change later, the system decides whether the plan is still safe and re-plans if it is not.
 
HeatShift is decision support. It does not replace the site supervisor or the safety officer.
 
## 3. Why this is more than a chatbot
 
A chatbot answers one question at a time. HeatShift keeps a shared case state, uses tools, retrieves rules with sources, checks its own work through a separate agent, and chooses its next step from the current situation. The route through the agents is not fixed. For example, a weak exemption claim sends the case to the compliance agent before any plan is made, and a weather change sends it back to the risk monitor and the scheduler.
 
 
## 4. How it works
 
### The agents
 
| Agent | File | Job |
|---|---|---|
| Intake Agent | `heatshift/agents/intake.py` | Reads the supervisor's message, fills in the case (date, site, crew, tasks, preferences) and finds missing information |
| Risk Monitor Agent | `heatshift/agents/risk_monitor.py` | Calls the weather tools, computes the hourly heat risk, and decides if an existing plan is still safe |
| Scheduler Agent | `heatshift/agents/scheduler.py` | Builds the hour-by-hour plan from the tasks, task order, heat limits, midday break and any constraints sent back by compliance |
| Compliance Agent | `heatshift/agents/compliance.py` | Checks exemption claims and reviews plans using the rule knowledge base (RAG). Can reject a plan and send constraints back |
| Executor | `heatshift/agents/executor.py` | After approval, writes the schedule document and sends the alert, with a fallback channel |
 
The agents share one case state (`heatshift/state.py`). They do not talk to each other directly. They read and write the state, and the planner decides who runs next.
 
### The planner loop (`heatshift/graph.py`)
 
After every agent finishes, control goes back to the planner. The planner looks at the state and picks the next step:
 
- a new supervisor message: Intake
- missing information: stop and ask
- no forecast yet: Risk Monitor
- an exemption claim not yet checked: Compliance
- no plan: Scheduler
- a plan not yet reviewed: Compliance
- a rejected plan: Scheduler again, with constraints (up to 3 rounds, then it stops and escalates)
- a plan that passed review: stop and wait for the supervisor
- an approved plan: Executor
 
This is a plain Python loop. It does not use LangGraph or any agent framework.
 
### The RAG pipeline (`heatshift/rag/`)
 
- `knowledge_base/` holds 9 documents (paraphrased from public sources) split into 37 short sections. Each section has a citation ID such as `MOHRE-3`, and each file records its source, link, date and how authoritative it is (official UAE source, news report, US guidance and so on).
- `build_index.py` splits the files at their section headings, embeds every section with `all-MiniLM-L6-v2` and saves a FAISS index.
- `retriever.py` embeds a question, returns the best sections with similarity scores, and reports "not found" when the best score is too low.
- A similarity score alone cannot tell whether a document really answers a question (a question about night shifts scored 0.57 against the midday-break rules). So the rule-book answer function adds a second check: the model is asked whether the retrieved rules actually answer the question, and the system refuses if they do not.
- The knowledge base does not cover everything. The gaps are listed in `knowledge_base/SOURCES.md`.
 
### The tools (`heatshift/tools/`)
 
| Tool | What it does |
|---|---|
| `weather.py` | Gets hourly temperature and humidity (stored sample days, or live from Open-Meteo). Can fail on purpose for testing |
| `heat_index.py` | Converts temperature and humidity into a heat index and a risk level (lower, moderate, high, very high), using the bands from the OSHA heat index guide |
| `acclimatization.py` | Gives the maximum hours in the heat for a worker, based on the NIOSH and OSHA schedules for new and returning workers |
| `schedule_validator.py` | Checks a plan for midday-break violations, heat-limit violations, wrong task order, double bookings and worker limits |
| `doc_generator.py` | Writes the approved schedule, heat table, compliance review with sources and a worker briefing (Word file, or HTML if Word output is not available) |
| `alert_sender.py` | Mock alert sender. Does nothing real, and is only called after approval |
 
The Risk Monitor and the Compliance Agent choose their tools themselves through a small tool-calling loop (`heatshift/agents/base.py`): the model replies with the tool and arguments it wants, the code runs the tool and returns the result.
 
### Human in the loop
 
The supervisor sees the plan, the compliance result and the sources. They can approve it, or reject it with written feedback ("no heavy work after 8:00"), which goes back through the Intake Agent and changes the next plan. The document and the alert are only produced after approval.
 
### How the rules are applied
 
- Outdoor work is not scheduled in hours 12:00 to 15:00 on dates inside the midday-break period, unless an exemption claim is supported by the rules (the compliance agent checks the supervisor's reason).
- Heavy work counts one heat level higher in direct sun (07:00 to 17:00). Work is allowed up to the "high" level, and never at "very high / extreme".
- Workers who are new to the heat get at most 20 percent of a normal day on day 1 (60 percent, 80 percent and so on after that), and no heavy work. Returning workers follow the 50 percent schedule.
- Work is counted in worker-hours. If fewer workers are eligible, a task takes more hours. If it does not fit, the plan says how much is left over and why.
 
 
## 5. What you need to run it
 
| Requirement | Details |
|---|---|
| Python | 3.10 or newer (the project was run on Python 3.14 on Windows) |
| Internet | Needed to install packages, to download the embedding model on the first run, and to reach the Groq API |
| Groq API key | One key, free tier is enough. Create it in the Groq console. This is the only key in the project |
| Libraries | Listed in `requirements.txt`: openai, sentence-transformers, faiss-cpu, streamlit, pandas, python-docx, python-dotenv, requests, numpy |
| Disk space | A few GB for the libraries and the embedding model |
 
No GPU is needed.
 
 
## 6. Setup
 
1. **Unzip the project** and open a terminal inside the folder that contains `app.py`.
   Avoid putting the folder inside OneDrive if you can. Syncing slows down package installs.
 
2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   venv\Scripts\activate            
   # source venv/bin/activate      
   ```
 
3. **Install the libraries**
   ```bash
   python -m pip install -r requirements.txt
   ```
 
4. **Add your Groq API key**
   - Copy `.env.example` and name the copy `.env` (same folder as `app.py`).
   - Open `.env` and paste your key after the equals sign, with no quotes:
     ```
     GROQ_API_KEY=your_key_here
     GROQ_MODEL=openai/gpt-oss-120b
     ```
   - `.env` is listed in `.gitignore`. Never write the key inside a `.py` file and never submit your `.env`.
 
5. **Build the knowledge base index (once)**
   ```bash
   python -m heatshift.rag.build_index
   ```
   The first run downloads the embedding model. You should see "Found 37 chunks" and a vector shape of (37, 384).
 
6. **Check the search (no API key needed)**
   ```bash
   python -m heatshift.rag.retriever
   ```
   It prints five test questions with the sections found and their similarity scores.
 
 
## 7. Running the application
 
```bash
python -m streamlit run app.py
```
 
The app opens in the browser.
 
- **Left side:** the conversation, the plan table, the compliance review with its sources, the approve and reject buttons, and the download button for the schedule.
- **Right side:** the live agent trace (every step each agent takes), the hourly heat table, and an "Ask the rule book" box that answers heat-safety questions from the knowledge base or says it cannot find them.
- **Sidebar:** forecast source (two stored sample days or live), switches to simulate a weather failure or an SMS failure, a button to refresh the forecast and re-check the plan, and a button to start a new case.
 
### A first message to try
 
> Plan for 20 July 2027 at our Dubai site. We have 10 workers on site and 2 of them are new to the heat, it is their first day. Tasks: rebar fixing takes 3 hours with 4 workers and is heavy work. Formwork takes 2 hours with 3 workers, it is medium work and starts after the rebar fixing. Site cleanup takes 2 hours with 2 workers and is light work.
 
Use a date between 15 June and 15 September so the midday break applies. The stored sample forecasts are meant for dates like this. The "live" forecast source only works for dates up to about 16 days ahead.
 
What you should see: the first plan is rejected because the two new workers are on heavy work and over their one-hour limit, the scheduler revises it, compliance approves it, and the app waits for your approval.
 
 
## 8. Reproducing the demonstrations
 
The seven evaluation scenarios can be run from the command line. They print the full agent trace.
 
```bash
python tests/run_scenarios.py 1      
python tests/run_scenarios.py all   
```
 
| # | Scenario | What it shows |
|---|---|---|
| 1 | Normal run | Compliance rejects the first plan, the scheduler revises it, the supervisor approves, the document and alert are created |
| 2 | Incomplete information | The system asks questions instead of guessing, then continues once they are answered |
| 3 | Changing requirements | More workers and a new task arrive after a plan exists, and the plan is rebuilt |
| 4 | Forecast change | The risk monitor reloads a worse forecast, decides the plan is no longer safe and a new plan is built |
| 5 | Tool failures | The weather service fails and a fallback is used, the SMS fails and another channel is used |
| 6 | Conflicting information | A weak exemption claim is checked against the rules and not accepted |
| 7 | RAG answers and refusals | A covered question is answered with citations, an uncovered one is refused |
 
To see what the Intake Agent understood and what compliance decided, run:
```bash
python tests/debug_case.py
```
 
The scenarios need the Groq key. The language model is not fully deterministic, so the wording of traces and sometimes the way a message is read can differ slightly between runs. The safety checks (heat index, limits, validation, scheduling) are plain code and give the same result for the same facts.
 

## Assumptions (project defaults, not from the sources)

- Work is planned in whole hour blocks from 05:00 to 19:00. The midday break blocks hours 12, 13 and 14 (it covers 12:30 to 15:00).
- Heat bands follow the OSHA heat index guide. Heavy work counts one level higher in direct sun (07:00 to 17:00). Work is allowed up to the "high" level, and not at "very high / extreme".
- Rest and water timings shown in the plan are simple defaults. The knowledge base only says to give more frequent rests and water about every 15 to 20 minutes.
- A normal day is 8 hours. Acclimatization limits use the NIOSH percentages on 8 hours.
- Task effort is counted in worker-hours (hours x workers). If fewer workers are eligible, a task takes more hours.

## Limitations

- Decision support only, not legal advice. The knowledge base holds paraphrased public sources and is incomplete (see `knowledge_base/SOURCES.md`).
- The heat index is an approximation and can underestimate real risk. Real sites need on-site readings.
- The model can misread a message. The Intake Agent asks questions, but the supervisor should check the plan.
- Alerts are mocked. Weather "live" mode only works for dates about 16 days ahead.
- Not production grade: no user accounts, no storage between sessions.

## Resources and acknowledgements

- LLM: `openai/gpt-oss-120b` through the Groq API
- Embeddings: `all-MiniLM-L6-v2` (sentence-transformers), FAISS for search
- Agent loop: LangGraph. UI: Streamlit. Documents: python-docx
- Weather: Open-Meteo (free API, no key). Sample forecasts in `data/forecasts.json` are synthetic
- Knowledge base sources: MoHRE, WAM, Khaleej Times, Morgan Lewis, CDC/NIOSH, OSHA (links in `knowledge_base/SOURCES.md`)
