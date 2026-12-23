# 45. Every price is in dollars

Accepted on 22 December 2026.

## Problem

Stripe turns the price on its payment page into the currency of the visitor's country. A visitor in Indonesia saw $10 a month on the page, and then Stripe asked for IDR 191,614.65.

## Options

- Show each visitor the prices in their own currency everywhere
- Turn the conversion off

## Choice

It's off, so Stripe asks for the amount that the page has shown.

## Downside

A real shop would sell more with local prices, and the bank of a customer in another country can add a fee.
