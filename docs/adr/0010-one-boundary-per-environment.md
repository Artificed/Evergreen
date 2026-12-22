# 10. Every environment has its own permissions boundary

Accepted on 22 December 2026.

## Problem

The pipeline creates the roles of the functions, and a permissions boundary caps what those roles can do. Until now that was one policy that only allowed logs and traces. The webhook also needs a table, a queue and a secret, and with a single boundary a preview could create a function that writes to staging's table.

## Options

- One boundary that allows the tables and queues of every environment
- One boundary that compares the tags of the role and the resource
- One boundary for each environment

## Choice

One boundary for each environment, like `evergreen-boundary-preview`, that only names the tables, queues, event buses and secrets of that environment. A deploy role can only hand out its own boundary.

## Downside

A new permission for a function has to be in the boundary first, and `infrastructure/bootstrap` is applied by hand. The first boundary, `evergreen-boundary`, also has to stay until no role uses it anymore.
