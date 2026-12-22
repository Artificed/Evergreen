# 5. One signed build goes to every environment

Accepted on 22 December 2026.

## Problem

Production has to run exactly what was tested on staging, and several Lambdas will share the same libraries.

## Options

- A new build for each environment
- Container images
- One build of zip files, with the Powertools layer that AWS publishes
- One build of zip files, with a layer made here

## Choice

A release builds once and signs the files with a GitHub build attestation. Staging and production both check that signature before they deploy. The API has its own zip, because only the API needs FastAPI, and all other functions share a second one. The shared libraries go in a layer made here, which is installed from `uv.lock` with the same versions and hashes that the tests use. Building the same commit twice gives identical zip files.

Only the newest release can wait for approval. A release that reaches staging cancels the older ones that nobody approved yet.

## Downside

Every library update means a new layer. A pull request makes its own build, so previews run files that aren't signed.
