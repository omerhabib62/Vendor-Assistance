# Demo script (2 minutes) and pitch outline

Before recording: run the sample once in `llm` mode so the cache holds the real model outputs, then the live click is instant. Say so if asked — it is the same model output, cached.

## Script

**0:00–0:20 — Problem**
"A procurement officer at a hospital in Karachi sends an RFQ and gets quotes back by email: some in the email body, some as PDFs. Today they retype every rate into Excel to build the comparative statement that auditors ask for. It's slow, and typing mistakes go unnoticed."

**0:20–0:35 — Input**
Show the inbox/folder: one RFQ, three quotes — one email, two PDFs.
"These are the quotes as they arrive. The suppliers don't log into anything."

**0:35–1:20 — Run**
Click *Process sample inbox*.
- "A model running on this laptop, Gemma 3 4B through Ollama, reads each quote into a fixed JSON format. Nothing leaves the machine."
- Point at the table: "The model doesn't do any maths. Python recomputes every amount at the RFQ quantities."
- Point at Crescent: "Crescent has the lowest rates on three items. But they left out the gauze, their grand total is off by 18,000 (they wrote 1,031,200, the lines add up to 1,013,200), and they gave no payment terms. So they aren't eligible."
- "MedLine is ranked first among the complete quotes, at 1,071,200."

**1:20–1:45 — Approve**
Show the draft PO, then click *Approve PO*.
"The PO only goes out once a person approves it, and even then the app doesn't send it — the officer does. Every run saves the file hashes, the raw model output and the approval with a timestamp, which is the record an auditor needs."
Open the audit-trail link for a second.

**1:45–2:00 — Close**
"It works with the quotes procurement teams already receive. Next we fine-tune on real Pakistani quotes and install it on site for hospitals and NGOs."

## 5 slides
1. **Problem** — quotes arrive by email/PDF → retyped into Excel → errors + slow + audit trail is manual. Who: procurement officers at NGOs and hospitals in Karachi. (Only add a number if you have a source for it.)
2. **Demo** — screenshot of the comparative statement with the Crescent flags visible; the one-line pitch.
3. **How it works** — inbox → local model reads (JSON schema, validated) → Python calculates and flags → human approves → audit record. Rule written on the slide: *"The model reads. Code calculates. A person approves."*
4. **Why different** — Khareed and other e-procurement portals need suppliers to quote inside the portal; this works on quotes as they already arrive. On-premise: data never leaves the building. No ERP integration needed.
5. **Roadmap** — fine-tune on Pakistani quotes (Urdu/English mix, scanned PDFs), item-wise split award, on-site install for hospitals/NGOs, IMAP/Gmail intake as default.
