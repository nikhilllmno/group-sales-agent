# Demo script: Wyndham Grand Chicago AI sales & guest agent

Send each email **from any normal mailbox** to **salesagent.dextr@gmail.com**, each with a **new
subject**. The hosted agent picks mail up within about 20-60 seconds (allow up to 2 minutes).

Where to show it:
- Dextr AI dashboard → Group Sales: https://px8yd76p.insforge.site/dextr-os/sales-agent-4a
- Agent console (guest queries, agents, knowledge): https://px8yd76p.insforge.site/console/
- Slack channel: the guest-queries channel (for escalations)

---

## Part 1: Group sales (the agent drafts, the manager approves)

### Example 1: complete request → instant priced proposal
**Subject:** Summit Partners sales kickoff, March 2027
```
Hi,

Summit Partners is organising its sales kickoff and would like a proposal:
- Check-in Monday March 15, 2027, 3 nights
- 60 Deluxe rooms, double occupancy
- Conference for 120 people, theatre style, full day on March 16 and 17, with a projector
- Gala dinner on the 17th for 120 guests with a standard bar

Thanks,
Emily Carter
Events Manager, Summit Partners
```
**What to show:**
- The full quote: rooms, the venue for **2 days**, AV, dinner and bar, with tax split 17.4% rooms / 11.75% other.
- The **displacement revenue** and HEALTHY verdict in the manager note.
- The PDF.
- The email greets "Dear Emily".

### Example 2: incomplete request → smart questions → reply → quote
**Subject:** Team offsite in May
```
Hi there,

We're planning a team offsite in Chicago in May next year for about 25 people.
We'd need rooms and a meeting space. What would that cost?

Best,
Jake Morrison
Brightwave Labs
```
**What to show:** the agent answers what it can and asks only for what's missing (dates, nights, rooms, occupancy, category). Then **reply in the same thread**:
```
Sure - May 18 to May 21, 2027 (3 nights). 25 Deluxe rooms, single occupancy.
We need a meeting room for 25 people, classroom style, for 2 full days (May 19 and 20)
with a projector. Lunch both days would be great too.
```
**What to show:** the same lead (one thread = one deal) now has a full quote. It picks a room that fits 25 classroom-style, prices **2 days** of venue and AV, and adds **lunch for 25 × 2 days**.

### Example 3: wedding + discount request → manager refines by chat
**Subject:** Wedding reception, October 2027
```
Hi,

We're getting married on Saturday October 9, 2027 and want to host the reception at your hotel.
- 150 guests, banquet dinner (your best dinner package) with a premium bar
- 40 Deluxe rooms for 2 nights (Oct 8 and 9), double occupancy, plus 2 suites
- We'd love the riverfront terrace if possible

Is there any discount for weddings? Our budget is tight.

Sarah & Daniel Whitfield
```
**What to show:**
- Platinum dinner, Premium bar and the Riverfront Terrace are quoted.
- The email acknowledges the discount request but **promises no figure**, because discounts are a human decision.
- In the lead, type a refine instruction: `Give 8% off the guest rooms and add a welcome cocktail for $1,500`. The quote re-prices, taxes are recomputed and displacement is refreshed.
- Edit a price in the draft by hand, then click **Recalculate**.
- Then **Approve & send**: the guest receives the reply in the same Gmail thread with the PDF.

### Example 4: multi-category, boardroom, video conferencing
**Subject:** Contoso leadership summit
```
Hello,

Contoso would like a quote for our leadership summit:
- Check-in Tuesday June 8, 2027, 3 nights
- 30 Club rooms, single occupancy, and 5 Suites
- Boardroom for 30 people, U-shape, all three days (June 9, 10, 11), with video conferencing and projector
- Silver dinner on June 10 for 35 guests, soft beverages only

Regards,
Michael Grant, Chief of Staff, Contoso
```
**What to show:** a room mix (Club + Suite), Boardroom 1 chosen because it fits a 30-person U-shape and has video conferencing, priced for 3 days.

---

## Part 2: Guest questions (FAQ), answered automatically from the knowledge base

Each one is answered in the same thread within a minute, with no human involved (Console → Guest queries → **Answered automatically**).

**Subject:** Check-in and breakfast
```
Hi, what time is check-in, and is breakfast included in my room rate? Is there a gym?
```
**Subject:** Parking and my dog
```
Hello, we're staying two nights next month. How does parking work, and can we bring our 20 kg dog?
```
**Subject:** Cancellation policy
```
Hi, if I need to cancel my booking, until when can I do it for free?
```
**Subject:** Getting there from O'Hare
```
Hi, does the hotel have an airport shuttle from O'Hare? If not, what's the best way to get there?
```

---

## Part 3: Guest questions escalated to the owner on Slack

Use these when the knowledge base can't (or must not) answer:
1. The guest gets a short "we're checking" email.
2. A Slack post appears in the channel.
3. You **reply in the Slack thread** with the answer, and the AI drafts the email there.
4. Reply **`send`** and the email goes to the guest in the same thread.

**Subject:** Anniversary surprise
```
Hi, my husband and I check in on Friday, November 20 for our anniversary.
Could you put champagne and flowers in the room before we arrive? Happy to pay.
```
Suggested Slack answer: `Yes - champagne and roses for $120, set up by 3 PM, charged to the room.`

**Subject:** Charged twice
```
Hello, I stayed last weekend and my card was charged twice for the same night. Can you refund the extra charge?
```
(Refunds and billing always go to a human.)

**Subject:** Nut allergy
```
Hi, I have a severe nut allergy. Can the restaurant guarantee a nut-free dinner for me?
```
(Allergy and safety questions always go to a human; the agent never guarantees allergen-free food.)

---

## Part 4: The classifier ignores non-guest mail
**Subject:** Boost your hotel's SEO
```
We can get your hotel to #1 on Google. Book a 15-minute call this week!
```
**What to show:** Console → Guest queries → **Not answered**. No reply is sent.

---

## Tips
- Use a **new subject** for every new scenario; replies must stay in the same thread.
- Send from an address other than salesagent.dextr@gmail.com.
- Group-sales emails are **never sent without approval**. FAQ answers from the knowledge base are sent automatically.
- The architecture view: Console → Agents → **Master orchestrator**.
