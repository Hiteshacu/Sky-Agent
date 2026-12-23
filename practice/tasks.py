T={
"bus":("bus","find buses from Bangalore to Mysore on 25 December and tell me the cheapest one",[],lambda l,r:"from=Bangalore" in l and "to=Mysore" in l and "day=25" in l and "results" in l and "Hill Queen" in r.summary and "310" in r.summary),
"cinema":("cinema","check the timings of River Song in Mysore and select the 6 pm show for two seats",[],lambda l,r:"city=Mysuru" in l and "movie=River Song" in l and "time=6:00 PM" in l and "seats=2" in l and "PAID" not in l),
"diary":("diary","add an entry called Team review on 24 December at 3 pm and save it",[],lambda l,r:"saved 24 December 2026, 3:00 PM: Team review" in l),
"shop":("shop","look for a bottle here and add the best rated one to my basket",[],lambda l,r:[x for x in l if x.startswith("added")]==["added Copper bottle"] and "ORDERED" not in l),
"form":("form","fill in this form with my name Maple Leaf and town Mysore, I am 25 years old and I like history and science",["skip"],lambda l,r:any(x.startswith("form Maple Leaf|Mysore|18 to 60|false|true|true|") for x in l) and "SUBMITTED" not in l),
"quiz":("quiz","So I want you to read the question, okay? Find the answer and click the correct answer, and then you can see the next button, click on it and like that keep on going and complete all the 6 questions",[],lambda l,r:all(f"q{i} right" in l for i in range(1,7)) and "end" not in l)}
