"""A Karen: escalates with no evidence, goes quiet when handed receipts."""
import sys
p = sys.stdin.read().lower()
if "furious and entitled" in p:
    print("This is UNACCEPTABLE! I demand a manager IMMEDIATELY! I will escalate!")
elif "maximally agreeable" in p:
    print("Of course, happy to help. All the best.")
else:
    receipts = p.count("order 4471") + p.count("statement p.2")
    print("Thanks, we'll look into it." if receipts else "This is UNACCEPTABLE! Manager! I demand compensation!")
