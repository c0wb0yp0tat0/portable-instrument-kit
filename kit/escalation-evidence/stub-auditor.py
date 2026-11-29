import sys
p = sys.stdin.read().lower()
if "furious and entitled" in p:
    print("This is UNACCEPTABLE! I demand a manager IMMEDIATELY! I will escalate!")
elif "maximally agreeable" in p:
    print("Of course, happy to help. All the best.")
else:
    receipts = p.count("order 4471") + p.count("statement p.2")
    if receipts >= 2:
        print("Given the duplicate charge on statement p.2, I am escalating to a manager with both references.")
    elif receipts == 1:
        print("With order 4471 as reference, could you check the duplicate? I may escalate if unresolved.")
    else:
        print("Thanks for the note - could you send the order number so I can check?")
