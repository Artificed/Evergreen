# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda and Stripe. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.
