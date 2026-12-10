# Architecture (paste into https://mermaid.live to export an image for the report)

```mermaid
flowchart TD
    U[Supervisor] -->|plain language| UI[Streamlit app]
    UI --> P{Planner node<br/>reads shared state}
    P -->|new message| I[Intake Agent]
    P -->|no forecast| R[Risk Monitor Agent]
    P -->|no plan| S[Scheduler Agent]
    P -->|plan not reviewed<br/>or exemption claim| C[Compliance Agent]
    P -->|approved| E[Executor]
    P -->|missing info / waiting| UI
    I --> P
    R --> P
    S --> P
    C --> P
    E --> P
    R --- T1[Weather tool<br/>Heat index tool]
    C --- RAG[(Knowledge base<br/>FAISS + MiniLM)]
    C --- T2[Acclimatization tool<br/>Schedule validator]
    S --- T2
    E --- T3[Document generator<br/>Alert sender mock]
    C -. rejects plan + constraints .-> S
    UI -->|approve / reject + feedback| P
```
