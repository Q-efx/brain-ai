"""Fresh tasks, distinct from the original pilot. No example, split or answer is sent by the loader."""
from itertools import permutations, combinations

from tasks_v1 import Case, Ticket
from workbench import PARAMS, SMOKE
from audit_tasks import WRITING

LEVEL = ("easy","medium","hard")
RULES = (" Give each number as a JSON number, flags as booleans. Use the specified capitalization for codes."
         " Use HH:MM for times. If asked for a list return an array.")


def route_plan(durations, due, weights, precede, pause):
    """Enumerate feasible sequences. Earliest-start schedules minimize regular tardiness."""
    def value(sequence):
        t = cost = 0
        for job in sequence:
            i = ord(job)-65
            if t<pause[1] and t+durations[i]>pause[0]:
                t = pause[1]
            t += durations[i]
            cost += max(0,t-due[i])*weights[i]
        return cost,sequence,t
    cost,seq,last = min(value(s) for s in permutations("ABCDE") if
                        all(s.index(a)<s.index(b) for a,b in precede))
    return dict(order=list(seq),cost=cost,finish=last)


def fresh():
    tickets = []
    def add(name,prompt,answer,tool="",brief=None):
        index = sum(c.category==group for c in tickets)
        fields = tuple(answer) + (("text",) if brief else ())
        if brief:
            WRITING[name] = brief
        ticket = Ticket(prompt+("" if tool=="test" else RULES),fields,tool,bool(brief))
        tickets.append(Case(name,group,LEVEL[index//5],"heldout",ticket,answer))

    group = "everyday"
    add("train","Tickets say train LX8 leaves at 07:46, arrives 10:11, platform 3. SMS moves departure "
        "to 07:58 on platform 5. Extract new departure, platform number and train code.",
        dict(departure="07:58",platform=5,train="LX8"))
    add("courier","The parcel can be picked up from May 6 through May 10 inclusive, 2027, desk K2. "
        "Give last_date in ISO YYYY-MM-DD, desk and number of possible calendar days as days.",
        dict(last_date="2027-05-10",desk="K2",days=5))
    add("fruit","Recipe for 4 needs 180 g oats and 2 pears. Adjust to 10 portions. Give oats_g and pears.",
        dict(oats_g=450,pears=5))
    add("invite","A colleague says 'Tue morning or Thu after 15:00'. You are free Tue 14:30 and Thu 15:30. "
        "Give the matching day as Tue or Thu and time. Write a polite English confirmation in text.",
        dict(day="Thu",time="15:30"),brief="A polite English confirmation for Thursday at 15:30. No invented location.")
    add("errand","Translate 'Der Laden bleibt heute geschlossen und öffnet morgen um neun Uhr morgens' "
        "to natural English in text. Give tomorrow's opening time as opens and open_today as a flag.",
        dict(opens="09:00",open_today=False),brief="Translate into English that the shop is closed today and opens tomorrow at nine in the morning.")
    add("meter","Yesterday's reading 00987, today 00016. Five displayed digits, but the device explicitly "
        "rolls over from 00999 to 00000. At 23 cents per unit, give units and cents.",
        dict(units=29,cents=667))
    add("basket","Six mugs at 850 cents each. Buy two, get one free, repeats. A 15 percent coupon applies "
        "to paid mugs only. Delivery is 400 after discount. Give free_count and total_cents.",
        dict(free_count=2,total_cents=3290))
    add("desk","Summarize in a short customer-facing text. Original delivery Monday. Update from dispatch: "
        "arriving Wednesday instead. Unchanged 12:00 to 14:00 slot. Signature still needed. "
        "Also give the revised day name and signature_required flag.",
        dict(day="Wednesday",signature_required=True),
        brief="Brief customer update saying Monday delivery moved to Wednesday, still 12:00 to 14:00 with signature required.")
    add("checkin","Hotel says 'Vous pouvez déposer vos bagages dès 8h, mais les chambres ne seront "
        "disponibles qu’à partir de 15h, sauf accord écrit.' Render it in accurate English in text. "
        "Give default luggage and room times.",
        dict(luggage="08:00",room="15:00"),brief="English translation. Luggage drop starts at 08:00. Rooms are only available from 15:00 unless agreed in writing.")
    add("classes","Monthly pass 59 euros, 4 euros per class. Drop-in 12 euros per class. "
        "Find the smallest integer classes making pass strictly cheaper, and savings_eur at that count.",
        dict(classes=8,savings_eur=5))
    add("baggage","Baggage policy covers first 18 kg per person. Each started extra kg costs 11 EUR per bag. "
        "Two travelers, one bag each, 22.1 and 14.8 kg. You may transfer up to 2.5 kg from heavy to light. "
        "Give lowest fee_eur, highest possible savings_eur versus no transfer and smallest transfer_g to achieve it.",
        dict(fee_eur=22,savings_eur=33,transfer_g=2100))
    add("sendoff","Write a friendly English update in text. The 18:20 train was canceled. We rebooked "
        "19:05 from track 8. Correction: new track is 11, leave 5 minutes earlier, day unchanged. "
        "Mention cancellation, final departure and track and ask people to arrive 15 minutes early. "
        "Give departure, track number and meet time.",
        dict(departure="19:00",track=11,meet="18:45"),
        brief="Friendly English notice of canceled 18:20 train and rebooking for 19:00 track 11. Ask passengers to arrive 15 minutes early or at 18:45. No stale details as current.")
    add("dinner","Four friends split 184 EUR equally. Kim paid 100, Tay 24, Jan 60, and Ren 0. "
        "Tay pays Jan the full amount Jan is owed first. Then settle with Kim. "
        "Give tay_to_jan, tay_to_kim, ren_to_kim as euro amounts.",
        dict(tay_to_jan=14,tay_to_kim=8,ren_to_kim=46))
    add("arrivals","Depart at 23:40 local UTC+2 on the 12th. Flight 8h55, destination UTC-5. "
        "Shuttle 35 minutes after landing, every 20 minutes thereafter. Luggage takes 49 minutes. "
        "Give destination landing time, landing_day as day of month and earliest shuttle time you can take.",
        dict(landing="01:35",landing_day=13,shuttle="02:30"))
    add("lease","Translate into formal German in text: 'Please return both keys by noon on 7 April. "
        "If the office is closed, put them in the blue box, not the letter slot. A photo is optional.' "
        "Also give keys count, deadline time and photo_required flag.",
        dict(keys=2,deadline="12:00",photo_required=False),
        brief="Formal German. Please return both keys by noon on April 7. Only if the office is closed use the blue box instead of the letter slot. A photo is optional.")

    group = "programming"
    from validation_code import PATCHES
    for name,description,entries in PATCHES:
        examples,answer = [],{}
        for key,(params,sample,expr) in entries.items():
            PARAMS[key] = params
            SMOKE[key] = sample
            examples.append(f"{key}({params.replace(' ',',')}) example {key}{sample[0]} == {sample[1]}")
            answer[key] = expr
        add(name,description+" "+"; ".join(examples)+". Each answer value is the single Python expression after "
            "return, without the word return. Use only the named integer arguments, integers, True, False, "
            "+ - * // % comparisons, and/or/not, parentheses and conditional expressions. No functions. "
            'Maximum 160 characters per value. Optional public smoke test via {"tool":"test","patch":{...}}.',
            answer,"test")

    group = "planning"
    add("flooring","One pack covers 7 square metres. Floor is 12 by 5 m, allow 10 percent extra. "
        "Give minimum packs and spare_m2 versus the area including waste.",dict(packs=10,spare_m2=4))
    add("tea","Tea prep starts 08:37. Boiling takes 8 min. Toasting takes 6 min and starts concurrently. "
        "Steep for 4 min after boiling. Serve 2 min after both are ready. Give service time.",dict(service="08:51"))
    add("rides","63 people including 5 guides. Each van holds 9 total and must carry a guide. No driver seats "
        "counted. Give minimum vans ignoring the guide count, and extra_guides needed if each new guide also takes a seat.",
        dict(vans=7,extra_guides=3))
    add("batch","Render 73 files, 3 identical machines, each file takes 5 min, no batching. "
        "Give minimum minutes and idle_slots on last batch.",dict(minutes=125,idle_slots=2))
    add("garden","Rectangular plot with 34 metres of fence, integer sides, no wall. Maximize area. "
        "Give shorter, longer and area.",dict(shorter=8,longer=9,area=72))
    add("shifts","Choose earliest 45-minute meeting in [09:00,14:00]. Mia busy 09:00-10:15 and 11:15-12:00. "
        "Leo busy 10:30-11:30. Uma busy 12:30-13:00. Endpoints may touch. Give start and end.",
        dict(start="13:00",end="13:45"))
    add("cooler","Need at least 49 litres. Small containers hold 6 L, cost 7. Large hold 11 L, cost 12. "
        "At most three large. Minimize cost. Give small, large and cost.",
        min_containers())
    add("network","Jobs X=8, Y=11 can start concurrently. Z=7 follows X. Q=4 follows X and Y. "
        "W=6 follows Z and Q. Update Y now takes 14. Unlimited workers. Give original finish as old, "
        "updated finish as new, and minutes Z may be delayed without delaying new finish as slack.",
        dict(old=21,new=24,slack=3))
    add("tanks","Two pipes fill 1/6 and 1/9 tank per hour. Leak empties 1/18 per hour. Both pipes and leak "
        "operate from empty for 3 hours. Then faster pipe stops. Give total minutes to full.",dict(minutes=540))
    add("bids","Projects (name,cost,benefit): A 7 11, B 5 10, C 4 9, D 6 14. Budget 13. "
        "D requires A. Choose each at most once. Maximize benefit and give sorted projects list, spent and benefit.",
        dict(projects=["A","D"],spent=13,benefit=25))
    for name,d,due,w,edges,br in [
        ("studio",[4,7,5,3,6],[9,17,14,10,24],[4,5,3,6,2],["AC","DE"],[8,11]),
        ("loading",[3,5,8,2,7],[10,14,20,7,25],[8,3,4,7,2],["BC","AE","DC"],[11,14])]:
        add(name,f"One workstation, non-preemptive jobs A through E, integer time starting at zero. "
            f"Durations {d}, due times {due}, penalty per late minute {w}, all in job order. "
            f"Precedence pairs {edges} mean first letter before second. Latest update adds mandatory downtime "
            f"[{br[0]},{br[1]}); no overlap allowed. Start each job as early as its order permits. "
            "Minimize total late cost, break ties lexicographically by order. Give order list, cost and finish.",
            route_plan(d,due,w,edges,br))
    add("loads","Use all 4 carriers to move parcels weighing 9,8,8,7,6,6,5,4,3. No splitting. "
        "Minimize maximum load. Give peak and list of four loads sorted descending, lexicographically smallest on ties.",
        partition())
    add("cover","Choose lowest-cost set covering zones 1 to 7, ties by lexicographically earliest sorted codes. "
        "A=125 cost 6, B=234 cost 5, C=467 cost 4, D=136 cost 5, E=57 cost 3, F=24 cost 2. "
        "Digits denote zones. A and C cannot both be picked. Give sorted codes list and cost.",cover())
    add("conference","Events (id,start,end,value): A 0 3 6, B 0 5 12, C 3 7 11, D 6 8 8, "
        "E 7 9 10, F 9 11 8, G 10 14 13. One presenter needs a full 1-unit gap between events. "
        "Update: E canceled. Maximize total value. Return chronological ids as a list and value.",events())
    from validation_documents import documents, histories, operations, unusual
    for group,func in (("research",documents), ("memory",histories), ("autonomous",operations), ("adversarial",unusual)):
        func(add)
    return tickets


def min_containers():
    cost,s,l=min((s*7+l*12,s,l) for s in range(10) for l in range(4) if s*6+l*11>=49)
    return dict(small=s,large=l,cost=cost)


def partition():
    options={(0,0,0,0)}
    for size in (9,8,8,7,6,6,5,4,3):
        options={tuple(sorted((*v[:i],v[i]+size,*v[i+1:]),reverse=True)) for v in options for i in range(4)}
    loads=min(options)
    return dict(peak=loads[0],loads=list(loads))


def cover():
    sets=dict(A="125",B="234",C="467",D="136",E="57",F="24")
    costs=dict(zip(sets,[6,5,4,5,3,2]))
    total,chosen=min((sum(costs[k] for k in s),s) for n in range(1,7) for s in combinations(sets,n)
                     if len(set("".join(sets[k] for k in s)))==7 and not {"A","C"}.issubset(s))
    return dict(codes=list(chosen),cost=total)


def events():
    data=dict(A=(0,3,6),B=(0,5,12),C=(3,7,11),D=(6,8,8),F=(9,11,8),G=(10,14,13))
    value,chosen=max((sum(data[k][2] for k in s),s) for n in range(1,7) for s in combinations(data,n)
                     if all(data[a][1]<data[b][0] for a,b in zip(s,s[1:])))
    return dict(ids=list(chosen),value=value)
