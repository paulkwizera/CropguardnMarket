# Seller approval and buying: design

**Why:** not everyone should be able to sell. A person asks, proves their crops are real, and the admin approves them.

## Rules
- Everyone gets the same kind of account. Selling is a permission added to it.
- To sell, a person sends a request: name, phone, village, what they grow, and a photo of their own crops. They then call or WhatsApp the admin (0734 890 309).
- A seller is `pending`, `approved`, `rejected` or `suspended`. Only the admin changes this, in `/admin/`. Rejecting or suspending needs a reason, which the seller sees.
- After approval, the seller must accept the market rules and give a WhatsApp number before adding products.
- Only approved sellers' products are on the market. Suspending hides them and deletes nothing.
- Anyone can buy, with or without an account. The order is saved, then the buyer messages the seller on WhatsApp.
- Only orders made while logged in appear in the buyer's history.

## Approaches
1. **Approve the seller once (chosen):** little work for the admin, and one place to check.
2. Approve every product: stricter, but every new crop has to wait for the admin.
3. Admin creates every seller: simplest, but nobody can apply on the site.

## Not included
- Market tax: see `2026-12-21-monthly-tax-design.md`.
- Existing sellers become `pending` until approved.
