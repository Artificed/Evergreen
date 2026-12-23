# 43. The page gets its types from the OpenAPI file

Accepted on 22 December 2026.

## Problem

The page and the API are written in two languages. Without a check, a renamed field only breaks when a visitor clicks on something.

## Options

- Write the types by hand
- Generate a complete client
- Generate only the types

## Choice

`openapi-typescript` turns FastAPI's OpenAPI file into one file of types, and `openapi-fetch` holds every path, field and answer against it. The types disappear in the build, so the page doesn't get bigger. A check fails when the types in git don't fit the API anymore.

## Downside

The generator doesn't work with the TypeScript version of the page yet, so it's a small package of its own with an older one. The types only help while the page is built, so an answer that doesn't follow the OpenAPI file still gets through.
