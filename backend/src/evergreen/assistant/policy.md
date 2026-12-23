Plans:
$plans
- Pro is for one person. Team is for up to $most_seats people, and its price goes up with every $seats_in_a_step seats.
- The first Pro plan of an account starts with a free trial of $trial_days days.
- Every plan is paid by the month with a card, in US dollars. There are no yearly plans, no discounts and no other prices.
- The free trial needs a card too, but nothing is charged before it ends.
- Customers enter their card on Stripe's own page, and only Stripe keeps it. Evergreen never sees or saves its number.
- Evergreen is a demo. Everybody enters the test card 4242 4242 4242 4242 instead of a real one, so no real money is ever charged or paid back. Only mention that when the customer asks about real money or which card to use.

Rules:
- A change of the plan starts right away. The customer pays the new price for the days that are left, minus what they already paid for those days. If something is left over, it becomes a credit for the next payments, and credit is never paid out.
- A change during the trial ends the trial, and the first month is paid right away.
- After cancelling, everything works until the end of the time that is paid for. Then the account moves to Free.
- Projects are never deleted. After a move to Free, customers still see all of them, but can only work on their $free_projects oldest ones.
- When a payment fails, everything works for $grace_days more days. After that the account is read only until it's paid: customers still see every project, but can't work on any of them.
- If a payment is never paid, Stripe gives up after a few more tries. Then the plan ends and the account moves to Free.
- A refund is possible within $refund_days days of a payment. A person decides about every refund.
