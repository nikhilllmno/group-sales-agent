"""Ten demo event scenarios for the Wyndham Grand Chicago tenant: facts (pipeline keys) plus the client's
enquiry email. Used by the displacement golden tests, the dashboard seed script and
WYNDHAM_GRAND_DEMO.md. Companies and addresses are fictional (.example domains).
"""
from __future__ import annotations

SCENARIOS = [
    {"id": "demo-pharma-jan", "email": "robert@helixpharma.example", "contact": "Robert Mitchell",
     "company": "Helix Pharma", "subject": "National sales conference - January",
     "facts": {"event_type": "conference", "num_rooms": 220, "room_type": "DLX",
               "occupancy": "double", "checkin": "2027-01-19", "nights": 3, "guests": 400,
               "needs_conference": True, "which_hall": "GRAND_BALLROOM", "needs_av": True,
               "conference_dinner": True, "dinner_package": "DINNER_PLATINUM"},
     "body": "Hi, Robert from Helix Pharma. We are planning our national sales conference for 400 "
             "people: 220 Deluxe rooms twin sharing for 3 nights from 19 January 2027, the Grand Ballroom "
             "Hall with full AV for the plenary and a Platinum gala dinner. Please send a proposal."},
    {"id": "demo-wedding-feb", "email": "emily@hartwellwedding.example", "contact": "Emily Hartwell",
     "company": "Hartwell-Carter Wedding", "subject": "Wedding stay and reception",
     "facts": {"event_type": "wedding", "num_rooms": 120, "room_type": "CLUB",
               "occupancy": "double", "checkin": "2027-02-12", "nights": 2, "guests": 300,
               "needs_conference": True, "which_hall": "RIVERVIEW_HALL", "needs_av": False,
               "conference_dinner": True, "dinner_package": "DINNER_PLATINUM",
               "drinks_package": "PREMIUM_BAR"},
     "body": "Hello, Emily here. We are hosting a wedding: 120 Club rooms for 2 nights from Friday "
             "12 February 2027, the Riverview Hall for the reception with a Platinum dinner for 300 "
             "guests and a premium bar. Could you share a proposal?"},
    {"id": "demo-it-offsite-nov", "email": "jessica@kitecloud.example", "contact": "Jessica Turner",
     "company": "KiteCloud", "subject": "Team offsite in November",
     "facts": {"event_type": "conference", "num_rooms": 40, "room_type": "DLX",
               "occupancy": "single", "checkin": "2026-11-15", "nights": 2, "guests": 40,
               "needs_conference": True, "which_hall": "LAKESHORE_ROOM", "needs_av": True},
     "body": "Hi, Jessica from KiteCloud. We need 40 Deluxe single rooms for 2 nights from Sunday "
             "15 November 2026 and the Lakeshore Room with a projector for a two-day team offsite."},
    {"id": "demo-board-may", "email": "michael@northstarvc.example", "contact": "Michael Brooks",
     "company": "Northstar Ventures", "subject": "Board meeting, 1 night",
     "facts": {"event_type": "board", "num_rooms": 15, "room_type": "DLX",
               "occupancy": "single", "checkin": "2027-05-10", "nights": 1, "guests": 15,
               "needs_conference": True, "which_hall": "BOARD_1", "needs_av": True},
     "body": "Michael from Northstar Ventures. 15 Deluxe single rooms for the night of Monday 10 May "
             "2027 and Boardroom 1 with video conferencing for our board meeting, please."},
    {"id": "demo-medical-dec", "email": "secretariat@midwestcardio.example", "contact": "Dr. Sarah Collins",
     "company": "Midwest Cardiology Society", "subject": "Annual congress, December 2027",
     "facts": {"event_type": "conference", "num_rooms": 300, "room_type": "DLX",
               "occupancy": "double", "checkin": "2027-12-06", "nights": 4, "guests": 900,
               "needs_conference": True, "which_hall": "GRAND_BALLROOM", "needs_av": True,
               "conference_dinner": True, "dinner_package": "DINNER_GOLD"},
     "body": "Dear team, the Midwest Cardiology Society annual congress: 300 Deluxe rooms twin "
             "sharing for 4 nights from Monday 6 December 2027, the Grand Ballroom with AV for 900 "
             "delegates and a Gold dinner on one evening. Please send your best proposal."},
    {"id": "demo-auto-launch-jun", "email": "events@voltmotors.example", "contact": "Daniel Reed",
     "company": "Volt Motors", "subject": "EV launch evening",
     "facts": {"event_type": "launch", "num_rooms": 80, "room_type": "DLX",
               "occupancy": "double", "checkin": "2027-06-17", "nights": 1, "guests": 500,
               "needs_conference": True, "which_hall": "RIVERFRONT_TERRACE", "needs_av": True,
               "conference_dinner": True, "dinner_package": "DINNER_GOLD",
               "drinks_package": "IMFL_BAR"},
     "body": "Hi, Daniel from Volt Motors. We are launching a new EV on Thursday 17 June 2027: "
             "Riverfront Terrace for 500 guests with AV, Gold dinner and a bar, plus 80 Deluxe rooms for "
             "one night for dealers flying in."},
    {"id": "demo-bank-summit-mar", "email": "office@meridianbank.example", "contact": "Laura Bennett",
     "company": "Meridian Bank", "subject": "Leadership summit, March",
     "facts": {"event_type": "conference", "num_rooms": 150, "room_type": "CLUB",
               "occupancy": "double", "checkin": "2027-03-10", "nights": 2, "guests": 250,
               "needs_conference": True, "which_hall": "RIVERVIEW_HALL", "needs_av": True,
               "conference_dinner": True, "dinner_package": "DINNER_GOLD"},
     "body": "Laura from Meridian Bank. Leadership summit for 250: 150 Club rooms twin sharing for "
             "2 nights from Wednesday 10 March 2027, Riverview Hall with AV and a Gold dinner."},
    {"id": "demo-cricket-aug", "email": "manager@chicagoblaze.example", "contact": "Kevin O'Connor",
     "company": "Chicago Blaze", "subject": "Team stay, 5 nights",
     "facts": {"event_type": "meeting", "num_rooms": 60, "room_type": "DLX",
               "occupancy": "double", "checkin": "2027-08-09", "nights": 5, "guests": 60,
               "needs_conference": False},
     "body": "Hi, Kevin, team manager for the Chicago Blaze. We need 60 Deluxe rooms twin "
             "sharing for 5 nights from Monday 9 August 2027 for the squad and staff. Rooms only."},
    {"id": "demo-film-crew-apr", "email": "production@lotusfilms.example", "contact": "Rachel Adams",
     "company": "Lotus Films", "subject": "Film crew long stay, April",
     "facts": {"event_type": "meeting", "num_rooms": 100, "room_type": "DLX",
               "occupancy": "single", "checkin": "2027-04-11", "nights": 7, "guests": 100,
               "needs_conference": False},
     "body": "Rachel from Lotus Films production. Our crew needs 100 Deluxe single rooms for 7 nights "
             "from Sunday 11 April 2027 while we shoot in Chicago. Rooms only, please quote."},
    {"id": "demo-awards-dec", "email": "gala@midwestbizawards.example", "contact": "Amanda Clarke",
     "company": "Midwest Business Awards", "subject": "Awards gala, December",
     "facts": {"event_type": "awards", "num_rooms": 50, "room_type": "DLX",
               "occupancy": "double", "checkin": "2026-12-12", "nights": 1, "guests": 600,
               "needs_conference": True, "which_hall": "GRAND_BALLROOM", "needs_av": True,
               "conference_dinner": True, "dinner_package": "DINNER_PLATINUM",
               "drinks_package": "PREMIUM_BAR"},
     "body": "Amanda from the Midwest Business Awards. Our awards gala on Saturday 12 December 2026: "
             "Grand Ballroom banquet for 600 with AV, Platinum dinner and premium bar, and 50 Deluxe "
             "rooms for one night for award winners."},
]
