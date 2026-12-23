# 30. User pools are kept apart by their tag

Accepted on 22 December 2026.

## Problem

Our policies name the resources of one environment, like `evergreen-staging-*`. Cognito gives every user pool a random ID and leaves its name out of the ARN, so a policy can't tell the pool of staging from the pool of a preview.

## Options

- One user pool for all previews and staging
- Allow every pool, and trust the settings of the function
- Allow every pool that has the tag of the environment

## Choice

Every environment has its own user pool. The functions and the pipeline can only use a pool when its `Environment` tag belongs to their environment. The pipeline can only create a pool with that tag, and it can't give a pool the tag of another environment.

## Downside

The tag is part of the security now, so somebody who changes it by hand can open a pool to another environment. The APIs in API Gateway already work the same way.
