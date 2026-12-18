# Balance Confirmation: User Manual

Every year the auditors ask us to confirm our figures with each major customer and
supplier. We send each party a **Confirmation of Transaction & Account Balance**
letter, and they sign it, stamp it and send it back. This feature does all of that in
ERPNext:

- works out who needs a letter (sales or purchases above 1 lakh in the year);
- fills in the figures from the books and prints the letter on the company letter head;
- keeps the signed copy each party returns;
- shows who has replied and who you still need to chase.

> **Screenshots** were taken on the test site. Party names, PANs and staff names are
> replaced with sample values; the figures are real. Dates on forms show in B.S.,
> with the A.D. date underneath.

---

## Contents

1. [Before you start](#1-before-you-start)
2. [The yearly routine at a glance](#2-the-yearly-routine-at-a-glance)
3. [See who needs a letter](#3-see-who-needs-a-letter)
4. [Create the letters](#4-create-the-letters)
5. [Check and print a letter](#5-check-and-print-a-letter)
6. [Mark the letter as sent](#6-mark-the-letter-as-sent)
7. [Store the signed copy](#7-store-the-signed-copy)
8. [Follow up on missing replies](#8-follow-up-on-missing-replies)
9. [What each status means](#9-what-each-status-means)
10. [Questions and fixes](#10-questions-and-fixes)

---

## 1. Before you start

| You need | Why |
|---|---|
| The **Accounts User** or **Accounts Manager** role | To create, print and submit letters. Only an Accounts Manager can cancel or delete one. **Auditors** can view letters and the report but cannot change them. |
| A **default Letter Head** on the Company | The letter prints with it at the top and bottom. You can pick a different one for each letter. |
| The year's **Fiscal Year** set up | Letters and the report work per fiscal year. |

**Where to find it:** search the awesome bar for **Balance Confirmation Letter** (the
list of letters) or **Balance Confirmation Status** (the report).

---

## 2. The yearly routine at a glance

```
 Status report ──► Create Missing Letters ──► Check & print ──► Submit (= Sent)
                                                                     │
       ▲                                                             ▼
       └──── Signed Copy: Not Received ◄──── Upload Signed Copy (Confirmed / Disputed)
```

1. Open the **Balance Confirmation Status** report for the year being audited.
2. Click **Create Missing Letters**.
3. Check each letter and print it.
4. **Submit** each letter once it is sent.
5. When a signed copy comes back, **Upload Signed Copy** on that letter.
6. Filter the report to **Signed Copy: Not Received** to see who to chase.

> **Which year?** Audits confirm the year that has **just closed**. All screens
> default to last fiscal year (for example 2025-2026, printed as **F/Y 2082/83**).
> Change it only if you really mean another year.

---

## 3. See who needs a letter

Open **Balance Confirmation Status** (or click **Status Report** on the letter list).

![Balance Confirmation Status report](images/status-report.png)

### Filters

| Filter | What it does |
|---|---|
| **Company** | The company sending the letters. |
| **Fiscal Year** | The year being confirmed (defaults to last year). |
| **Party Type** | Leave **empty** to see customers and suppliers together, or choose **Customer** or **Supplier**. |
| **Sales / Purchases Above (VAT incl.)** | The limit. It starts at **Balance Confirmation Limit** in **Nepal Compliance Settings** (Tax tab, 1,00,000 by default). A customer is listed when its sales exceed it; a supplier when its purchases exceed it. |
| **Show All Parties** | Also list every customer and supplier below the limit that had invoices in the year or has a ledger balance. They show as **Below Limit**. |
| **Signed Copy** | **Received**: parties that returned a signed letter. **Not Received**: everyone still pending. Empty: everyone. |

### Columns

| Column | Meaning |
|---|---|
| **Party Type / Party / Name / PAN** | Who the row is for. |
| **Also** | The same business on the other side. For example, a customer that is also our supplier. One letter covers both sides. |
| **Sales / Purchases (VAT incl.)** | Turnover with that party in the year. |
| **Confirmation** | Where it stands (see [statuses](#9-what-each-status-means)). |
| **Letter** | Click to open the letter. |
| **Closing Balance (Dr +)** | The balance as per our books. Positive means the party owes us. |
| **Balance as per Party** | Only filled in when the party disputed the balance. |
| **Reply Date / Signed Copy** | When they replied, and a **View** link to the scanned copy. |

The boxes at the top count **Parties, Confirmed, Disputed, Awaiting Reply and Not
Sent**. Rows that need action come first.

---

## 4. Create the letters

### All at once (recommended)

In the **Balance Confirmation Status** report, set the Company, Fiscal Year and
(optionally) Party Type, then click **Create Missing Letters** and confirm.

A draft letter is created for every listed party that does not have one yet. Parties
that already have a letter are skipped, so running it twice is safe.

You can do the same from the letter list: **Create Letters**. That dialog also lets
you set the **Letter Date** and **Letter Head**.

To draft letters for **particular parties only**, choose the **Party Type**, then pick
them in **Parties**. Their turnover doesn't matter, so this also works for parties
below the limit; the limit field hides while parties are chosen. Parties that
already have a letter for the year are skipped.

![Draft Letters for Customers and Suppliers dialog](images/create-for-parties-dialog.png)

### For one party

Open the **Customer** (or **Supplier**) and click **Create → Balance Confirmation**.

![Create menu on a Customer](images/customer-create-menu.png)

In the dialog:

- **Company**: the company sending the letter.
- **Fiscal Year**: filled in with last year.
- **Letter Head**: leave empty to use the company's default.

Then click **Print** to go straight to the letter, or **Open Letter** to open the
form. If the party already has a letter for that year, you get that letter; a second
one is never created.

![Balance Confirmation Letter dialog](images/party-dialog.png)

### Customers that are also suppliers

When a customer is also our supplier, it gets **one letter** with both its Sales and
its Purchase Turnover and a single netted balance. ERPNext treats them as the same
business when:

- they are linked with a **Party Link** (Accounts › Party Link), or
- exactly one supplier has the **same PAN** as the customer.

If two different businesses are wrongly paired, correct the PAN on one of them
before creating the letter.

---

## 5. Check and print a letter

Open the letter from the list or the report.

![A draft letter](images/letter-form-draft.png)

*A draft letter for a customer that is also a supplier: the supplier record shows
under **Linked Supplier / Customer**, and its purchases are included.*

### The printed letter

![Printed balance confirmation letter](images/printed-letter.png)

*A real render for a customer that is also a supplier. The party's name and PAN are
replaced with sample values.*

| Row | Where the figure comes from |
|---|---|
| **Opening Balance** | The party's balance at the start of the year, including opening entries. |
| **Sales Turnover** | Submitted Sales Invoices in the year (returns net off), split into **Taxable**, **VAT** and **Non-Taxable**. |
| **Purchase Turnover** | Submitted Purchase Invoices in the year, split the same way. |
| **Closing Balance** | The balance at the end of the period. For a customer that is also a supplier, both ledgers are netted into one figure. |

- **Dr** means the party owes us; **Cr** means we owe the party.
- Empty Taxable, VAT or Non-Taxable cells mean zero, as in the original letter.
- The **F/Y** in the reference line is the Nepali fiscal year (2082/83). The date
  line shows both the English and the B.S. date.
- The letter asks for a reply within **15 days**. You can change this per letter in
  **Reply Within (Days)**.

### Figures look wrong?

- While the letter is a **draft**, the figures follow the books. Click **Refresh
  Figures** after posting a missing invoice or entry.
- Check the **Fiscal Year** on the letter first. Most "missing" figures come from a
  letter made for the wrong year.

### Printing

Use **Print** (or the printer icon) as usual. In the print view you can pick another
**Letter Head**, or untick it to print on pre-printed letter-head paper. **PDF**
gives an A4 file you can email.

---

### Company stamp and signature

A sent (submitted) letter prints the company stamp and the signature of the person
who submitted it, above **Authorised Signatory**. Drafts print neither.

- Turn them on, or change their size and position, in **Nepal Compliance Settings →
  Printing → Stamp & Signature**, on the row for the **Balance Confirmation Letter**
  print format.
- The stamp is **Company → Company Stamp**; the signature is the submitter's
  **User → Signature** (use a transparent PNG, or it hides the stamp).
- **Signed By** on the letter shows whose signature prints. Their full name prints as
  **Name:** under "Authorised Signatory"; a draft shows a blank line there.

## 6. Mark the letter as sent

Once the letter has gone out, **Submit** it. This:

- sets the status to **Sent**;
- **freezes the figures** as they were sent, so later postings don't change them.

If the reply has not arrived 15 days after the **Letter Date**, the status shows
as **No Reply** in the list and the report.

> If figures must change after sending, **Cancel** the letter, **Amend** it, then
> print and send the new one.

---

## 7. Store the signed copy

When the party returns the signed and stamped letter, scan or photograph it, then:

1. Open the party's letter.
2. Click **Upload Signed Copy**.
3. Attach the scan.
4. Choose the **Result**:
   - **Confirmed**: the party agrees with our figures.
   - **Disputed**: the party does not agree. Enter the **Balance as per Party**
     (positive if they say they owe us) and a remark.
5. Set the **Reply Date** and click **Save**.

![Party's Reply dialog](images/upload-signed-copy.png)

The file is stored on the letter, under its attachments, and the status changes to
**Confirmed** or **Disputed**.

![A confirmed letter](images/letter-confirmed.png)

The reply is kept in the **Party's Reply** section at the bottom of the letter:

![Party's Reply section](images/letter-reply-section.png)

Afterwards:

- **View Signed Copy** opens the stored file.
- **Update Reply** replaces the file or changes the result.

> **Forgot to submit?** You can upload on a draft too. The button then says **Submit
> with Reply**, and the letter is submitted with the reply, freezing its figures.

---

## 8. Follow up on missing replies

In **Balance Confirmation Status**:

- **Signed Copy: Not Received** lists everyone still pending: no letter yet, draft,
  sent, or no reply.
- **Signed Copy: Received** lists every party that has returned a signed copy.
- **Party Type** narrows either list to customers or suppliers.

Use **Pick Columns**, **Export** or **Print** on the report as with any ERPNext report.

The **Balance Confirmation Letter** list has the same statuses as coloured tags. Its
sidebar filters on **Status**, **Party Type**, **Party**, **Company** and **Fiscal Year**.

![Balance Confirmation Letter list](images/letter-list.png)

---

## 9. What each status means

| Status | Colour | Meaning | Next step |
|---|---|---|---|
| **No Letter** | red | Above the limit, but no letter created yet (report only). | Create Missing Letters. |
| **Below Limit** | grey | Below the limit and no letter (report only, with Show All Parties). | None needed; create one from the party if you want. |
| **Draft** | red | Letter created, not yet sent. | Check, print, send, Submit. |
| **Sent** | blue | Submitted; waiting for the party, still within the reply period. | Wait. |
| **No Reply** | yellow | Sent, and the reply period has passed. | Chase the party. |
| **Disputed** | orange | Signed copy received, but the party's balance differs. | Reconcile with the party. |
| **Confirmed** | green | Signed copy received and the party agrees. | Done. |
| **Cancelled** | grey | Letter cancelled. | Amend it if a new letter is needed. |

---

## 10. Questions and fixes

**The Taxable and VAT cells are empty.**
Empty cells are zeros. Usually the letter is for a year with no invoices for that
party. Check the **Fiscal Year**: for the audit it should be the year that just
closed. Delete the draft and create it again for the right year.

**A party shows "Also" with a business I don't recognise.**
The two records share a PAN. Fix the PAN on the wrong record (or remove the Party
Link) before creating the letter.

**"... already has a balance confirmation letter for ..."**
Each party gets one letter per year, counting the other side of a
customer-supplier pair. Open the letter named in the message instead.

**A party below the limit needs a letter too.**
Create it from the Customer or Supplier (**Create → Balance Confirmation**). It then
appears in the report as well.

**How do I change the 1 lakh limit?**
In **Nepal Compliance Settings → Tax → Balance Confirmation Limit**. The report,
the list view's bulk create and Create Missing Letters all start from it. Empty
means 1,00,000.

**Does the limit include VAT?**
Yes. It uses invoice grand totals (VAT included, returns netted). Sales and purchases
are checked separately, so a party is listed when either side exceeds the limit.

**Can I change the letter text?**
The wording is in the **Balance Confirmation Letter** print format. Ask the
developers; see `DEVELOPER.md`.
