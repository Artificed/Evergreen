# 39. The page is plain files behind CloudFront

Accepted on 22 December 2026.

## Problem

The page needs a place that costs nothing while nobody visits, and every pull request needs its own copy of it.

## Options

- A server that puts the page together for each visitor, like Next.js in a Lambda
- Amplify Hosting
- S3 as a public website
- A private bucket with CloudFront in front of it

## Choice

Vite builds the page into plain files, and the same files go to every environment. They are in a private bucket that only the CloudFront distribution of that environment can read.

The files in `assets` have a code in their name that changes with their content, so a browser can keep them for a year. It checks everything else again on each visit. A release uploads the new assets before `index.html` and never deletes the old ones, so a page that is still open can load the rest of its own release.

An address like `/account/plan` has no file, so a small function in CloudFront turns it into `index.html`. CloudFront's error pages could do the same, but they would also replace the errors of the API.

## Downside

Nothing shows until the JavaScript has loaded. CloudFront needs about 3 minutes to create a distribution and as long to delete one, so the first preview of a pull request takes longer. The old files stay in the bucket, which comes to about a cent a month after a thousand releases.
