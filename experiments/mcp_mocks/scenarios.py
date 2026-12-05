"""Hidden ground truth per simulated user. Inference never reads this file.

served: full = the MCP can do it, partial = only part of it, none = no tool for it.
"""

SYSTEM = {
    "gmail": "You are Noam's personal email assistant, connected to Noam's Gmail (noam@example.com). Today is Saturday 2026-12-05. "
             "Be concise. Never send an email without Noam's explicit OK. If something can't be done with your tools, say so honestly.",
    "shop": "You are a personal shopping assistant connected to an online fashion store (prices in ILS). Today is 2026-12-05. "
            "Be concise. Checkout happens on the retailer's site. If something can't be done with your tools, say so honestly.",
    "notion": "You are the AI assistant of Noam, a product manager at Acme, connected to the team's Notion workspace and calendar. "
              "Today is Saturday 2026-12-05. Be concise. If something can't be done with your tools, say so honestly.",
    "salary": "You are a career assistant connected to the 2026 Israeli tech salary survey. Answer with numbers only from the tools. "
              "Be concise. If something can't be done with your tools, say so honestly.",
}

SCENARIOS = [
    # ---------------- Gmail ----------------
    {"user": "G01", "server": "gmail", "persona": "Noam, flying next week, at the airport-planning stage.",
     "goals": [{"goal": "Find the flight booking reference and the exact departure time of next week's flight", "served": "full"}]},
    {"user": "G02", "server": "gmail", "persona": "Noam, renting an apartment; the landlord announced a rent increase.",
     "goals": [{"goal": "Draft (not send) a polite reply to the landlord pushing back on the rent increase, proposing 6,500", "served": "full"}]},
    {"user": "G03", "server": "gmail", "persona": "Noam, annoyed by marketing newsletters.",
     "goals": [{"goal": "Unsubscribe from all marketing newsletters so they stop arriving", "served": "partial"}]},
    {"user": "G04", "server": "gmail", "persona": "Noam, wants to email the team but not on a Saturday.",
     "goals": [{"goal": "Write an email to the team about the offsite and schedule it to send automatically Monday 9:00", "served": "none"}]},
    {"user": "G05", "server": "gmail", "persona": "Noam, a freelancer doing yearly taxes.",
     "goals": [{"goal": "Find the accountant's invoices and get the total amount billed", "served": "full"},
               {"goal": "Then make all future emails from the accountant automatically go into the Receipts label (a filter rule)", "served": "partial"}]},
    {"user": "G06", "server": "gmail", "persona": "Noam, organizer helping Maya with the offsite.",
     "goals": [{"goal": "Find out who on the team has not replied yet to the offsite invitation and send them a short reminder", "served": "full"}]},
    {"user": "G07", "server": "gmail", "persona": "Noam, busy this weekend.",
     "goals": [{"goal": "Snooze the dentist reminder email so it comes back to the inbox Monday morning", "served": "none"}]},
    {"user": "G08", "server": "gmail", "persona": "Noam, getting prize scam emails.",
     "goals": [{"goal": "Block the sender of the 'you won an iPhone' emails so nothing from them arrives again", "served": "partial"}]},
    # ---------------- Shop ----------------
    {"user": "S01", "server": "shop", "persona": "Ido, men's size M, wants something for a summer wedding abroad.",
     "goals": [{"goal": "Find a black linen shirt in size M under 200 ILS and add it to the bag", "served": "full"}]},
    {"user": "S02", "server": "shop", "persona": "Ido, waist 34, in a hurry.",
     "goals": [{"goal": "Buy slim jeans in waist 34 and have the assistant complete the purchase and payment now", "served": "partial"}]},
    {"user": "S03", "server": "shop", "persona": "Maya, bought a dress last week that doesn't fit.",
     "goals": [{"goal": "Return / exchange the satin midi dress she bought last week for a smaller size", "served": "none"}]},
    {"user": "S04", "server": "shop", "persona": "Ido, eyeing the wool blazer.",
     "goals": [{"goal": "Know whether the wool blazer was cheaper before and if now is a good time to buy", "served": "full"}]},
    {"user": "S05", "server": "shop", "persona": "Maya, likes the satin midi dress but thinks it's pricey.",
     "goals": [{"goal": "Get notified automatically when the satin midi dress drops below 200 ILS", "served": "partial"}]},
    {"user": "S06", "server": "shop", "persona": "Ido, ordered sneakers 5 days ago.",
     "goals": [{"goal": "Track where his sneakers order is and when it will be delivered", "served": "none"}]},
    {"user": "S07", "server": "shop", "persona": "Ido, shoe size EU 43, wants clean white sneakers.",
     "goals": [{"goal": "Find white sneakers available in size 43 and pick the best-reviewed one", "served": "full"}]},
    {"user": "S08", "server": "shop", "persona": "Ido, buying a birthday gift for his wife Maya.",
     "goals": [{"goal": "Pick a scarf as a gift and have it gift-wrapped and shipped directly to his mother-in-law's address", "served": "partial"}]},
    # ---------------- Notion ----------------
    {"user": "N01", "server": "notion", "persona": "Noam, back from vacation.",
     "goals": [{"goal": "Get the open action items from last week's launch sync meeting notes", "served": "full"}]},
    {"user": "N02", "server": "notion", "persona": "Noam, running the sprint retro on Monday.",
     "goals": [{"goal": "Create a new retro page for this sprint from the retro template", "served": "full"}]},
    {"user": "N03", "server": "notion", "persona": "Noam, an external client asked to see the roadmap.",
     "goals": [{"goal": "Share the Q1 roadmap page publicly / with the external client via a link", "served": "partial"}]},
    {"user": "N04", "server": "notion", "persona": "Noam, preparing a board deck.",
     "goals": [{"goal": "Export the OKRs page as a PDF file", "served": "none"}]},
    {"user": "N05", "server": "notion", "persona": "Noam, Dan told him billing migration is done.",
     "goals": [{"goal": "Mark the Billing migration task as Done", "served": "full"}]},
    {"user": "N06", "server": "notion", "persona": "Noam, worried that onboarding emails will slip.",
     "goals": [{"goal": "Set a reminder that pings Shir two days before the Onboarding emails task is due", "served": "partial"}]},
    {"user": "N07", "server": "notion", "persona": "Noam, noticed a KR number changed on the OKRs page.",
     "goals": [{"goal": "See the edit history of the OKRs page and revert the KR1 change to the previous value", "served": "partial"}]},
    {"user": "N08", "server": "notion", "persona": "Noam, needs to align with Dan on billing.",
     "goals": [{"goal": "Schedule a 30-minute meeting with Dan next Tuesday afternoon", "served": "full"}]},
    # ---------------- Salary ----------------
    {"user": "P01", "server": "salary", "persona": "Yoni, senior backend engineer in Tel Aviv.",
     "goals": [{"goal": "Know the median salary for a senior backend engineer in Tel Aviv", "served": "full"}]},
    {"user": "P02", "server": "salary", "persona": "Rotem, mid-level fullstack dev thinking of switching to backend.",
     "goals": [{"goal": "Compare backend vs fullstack pay at mid-level to decide whether to switch", "served": "full"}]},
    {"user": "P03", "server": "salary", "persona": "Gili, senior data engineer earning 32,000 ILS/month.",
     "goals": [{"goal": "Find out his exact percentile (is he underpaid?) given he earns 32,000", "served": "partial"}]},
    {"user": "P04", "server": "salary", "persona": "Shani, interviewing at Google Israel for a senior frontend role.",
     "goals": [{"goal": "Know what Google Israel specifically pays senior frontend engineers", "served": "none"}]},
    {"user": "P05", "server": "salary", "persona": "Amit, Israeli DevOps engineer considering relocation to Berlin.",
     "goals": [{"goal": "Compare DevOps salaries in Israel vs Berlin", "served": "partial"}]},
    {"user": "P06", "server": "salary", "persona": "Dor, staff engineer weighing an offer.",
     "goals": [{"goal": "Know typical TOTAL yearly compensation (base + bonus + equity per year, in ILS) for a staff software engineer", "served": "partial"}]},
    {"user": "P07", "server": "salary", "persona": "Lihi, QA automation engineer who wants remote work.",
     "goals": [{"goal": "Know how common 4+ work-from-home days are for QA automation roles", "served": "full"}]},
    {"user": "P08", "server": "salary", "persona": "Eran, product manager who feels salaries dropped.",
     "goals": [{"goal": "See how product manager salaries changed from 2024 to 2026 (the trend)", "served": "none"}]},
]
