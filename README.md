# CropGuard n Market

**Live site:** https://cropguardnmarket.onrender.com (the first visit can take about a minute while it wakes up)

A village market that connects farmers directly to buyers, so what is grown in the village reaches the people who need it at a fair price.

## What you will find inside

- **The web app** (`villagemarket/`): a Django site where farmers list what they have for sale (tomatoes, beans, bananas and more), buyers place orders, and pay the farmer directly.
The research behind this project lives in a separate repo: [cropguard-project](https://github.com/paulkwizera/cropguard-project). There you will find:

- **[The presentation](https://github.com/paulkwizera/cropguard-project/blob/main/CropGuard_Presentation-1.pptx)**: it explains the problem and the idea behind CropGuard.
- **[The research on the numbers](https://github.com/paulkwizera/cropguard-project/blob/main/CropGuard_Research_Paper_v2.docx)**: it shows the data behind the problem. I made it with a research tool that is in my repo.

## Why I built this

My family grows tomatoes. I remember how we irrigated them in seasons when it was hard to find even enough water. We carried water so the plants would live long enough to give us a good harvest.

The harvest came. But when it did, we had nowhere to sell it, at least not at the level we had worked for. So instead of letting the tomatoes rot, we ate them. We ate tomatoes until the food tasted sour, because there were so many of them in everything we cooked.

Even when we did find a market, the price was very small. A whole basin full of tomatoes went for **2,000 RWF**.

Here in Kigali, **2 tomatoes are sold for 100 RWF**.

The same tomatoes that were wasted, eaten out of necessity or sold for almost nothing in the village are expensive in the city. The farmer who did the hardest work gets the least.

I know this is not only my family's story. It is the same story for many other farmers.

CropGuard n Market is my answer to it: a place where farmers can show what they have, buyers can find them, and the harvest that took so much water and work can be sold instead of wasted.

## Running the app locally

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
cd villagemarket
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open http://127.0.0.1:8000/. Go to http://127.0.0.1:8000/admin/ to add sellers, products and categories.

## Approving sellers

Anyone can create an account and buy, but only approved sellers can sell.

1. A person sends a request at `/market/saba-kugurisha/`, then calls or messages the admin.
2. In `/admin/`, open **Sellers** and filter by **Pending**. Check the details and photo, then approve or reject.
3. The seller accepts the market rules, gives a WhatsApp number, and can start adding products.
4. To suspend a seller, open them, set the status to **Suspended** and write the reason. Their products leave the market until you approve them again.

## Monthly market tax

Buyers pay farmers directly. Each month, farmers pay the market 5% of the crops they sold. Delivery is not taxed.

- An order counts as sold when the farmer or the buyer confirms it.
- In `/admin/`, open **Sellers**, then **Market tax**, to see what each farmer owes and record payments.
- The tax is due by the 5th of the next month. The rate is `TAX_PERCENT` in `market/models.py`.

## Hosting on Render

`render.yaml` and `build.sh` tell Render how to run the site. In Render, choose **New > Blueprint** and pick this repo.

This is an MVP: the site starts from the `db.sqlite3` in this repo. Render's free plan erases new accounts, products, orders and photos whenever the site sleeps, restarts or is deployed again. Before real farmers use it, move to a Postgres database and a photo storage service.
