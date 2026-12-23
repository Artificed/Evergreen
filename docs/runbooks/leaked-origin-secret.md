# The secret between CloudFront and the API has leaked

CloudFront sends a secret header with every request for the API, and the API refuses a request without it. Whoever knows the secret can ask the API directly and make up the visitor's address, so the limit of 3 demo accounts a day doesn't stop them. They still can't see the account of anybody else, because that needs a token.

Raise `origin_secret_version` in `infrastructure/environments/<environment>/main.tf`, or add it when it isn't there yet:

```hcl
module "evergreen" {
  source = "../../modules/evergreen"

  origin_secret_version = 2
```

The deployment first waits until CloudFront sends the next secret everywhere, and then the API stops accepting the old one. Nobody who uses the page notices it.

The Terraform state has the secret that is in use and the next one. When somebody has read the state, do this twice, with one deployment for each step.
