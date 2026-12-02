"""
Builds qa/QA_Test_Contract_Northwind_HarborQuill.pdf: a fictional SaaS contract with
planted risks whose expected audit results are listed in qa/GROUND_TRUTH.md.
Run: .venv/Scripts/python.exe qa/make_test_contract.py
"""
import re
from pathlib import Path

import pymupdf as fitz

OUT = Path(__file__).resolve().parent / "QA_Test_Contract_Northwind_HarborQuill.pdf"

BODY = """
<h1>MASTER SUBSCRIPTION SERVICES AGREEMENT</h1>
<p>This Master Subscription Services Agreement (the "Agreement") is entered into as of 1 January 2027
(the "Effective Date") by and between <b>Northwind Lattice Systems Pvt. Ltd.</b>, a company incorporated
in India with its registered office at 14 Harbourline Road, Pune 411001 (hereinafter the "Provider"),
and <b>Harbor Quill Retail Inc.</b>, a Delaware corporation with offices at 220 Mill Street, Wilmington,
DE 19801 (hereinafter the "Customer"). Provider and Customer are each a "Party".</p>

<h2>1. DEFINITIONS</h2>
<p>1.1 "Services" means the hosted inventory-forecasting platform, implementation and support described in Schedule A.</p>
<p>1.2 "Customer Data" means all data, records and files uploaded to the Services by or on behalf of Customer.</p>
<p>1.3 "Confidential Information" means non-public business, technical or financial information disclosed by Provider to Customer.</p>
<p>1.4 "Deliverables" means all reports, configurations, integrations, models and other work product produced under this Agreement.</p>

<h2>2. TERM AND RENEWAL</h2>
<p>2.1 This Agreement commences on the Effective Date and continues for an initial term of three (3) years (the "Initial Term").</p>
<p>2.2 Upon expiry of the Initial Term, this Agreement shall automatically renew for successive renewal terms of three (3) years each,
unless Customer delivers written notice of non-renewal at least one hundred and twenty (120) days before the end of the then-current term.</p>

<h2>3. FEES AND PAYMENT</h2>
<p>3.1 Customer shall pay the fees set out in Schedule A. All invoices are payable within fifteen (15) days of the invoice date.</p>
<p>3.2 Provider may increase any fees at its sole discretion once in each contract year by up to twenty-five percent (25%) on thirty (30) days' notice.</p>
<p>3.3 Overdue amounts bear interest at three percent (3%) per month. If any amount remains unpaid three (3) days after its due date,
Provider may suspend the Services immediately and without further notice until all amounts are paid in full.</p>

<h2>4. SERVICE LEVELS</h2>
<p>4.1 Provider shall make the Services available 99.9% of the time in each calendar month, excluding scheduled maintenance announced 48 hours in advance.</p>
<p>4.2 For each full one percent (1%) by which availability falls below 99.9% in a month, Customer shall receive a service credit equal to
ten percent (10%) of that month's subscription fee.</p>

<h2>5. DATA SECURITY</h2>
<p>5.1 Provider shall maintain administrative, physical and technical safeguards consistent with ISO/IEC 27001 to protect Customer Data.</p>
<p>5.2 Provider shall notify Customer in writing within forty-eight (48) hours after becoming aware of any Security Incident involving Customer Data.</p>

<h2>6. SUBCONTRACTING</h2>
<p>6.1 Provider may subcontract or delegate any of its obligations to any third party at any time without notice to or consent of Customer.
Provider shall not be responsible or liable for any act or omission of its subcontractors.</p>

<h2>7. INTELLECTUAL PROPERTY</h2>
<p>7.1 Provider owns all right, title and interest in the Services and in all Deliverables, including any customizations, integrations and
models developed specifically for Customer and paid for by Customer.</p>
<p>7.2 Provider grants Customer a non-exclusive, non-transferable licence to use the Deliverables during the term, which Provider may revoke at any time.</p>

<h2>8. CONFIDENTIALITY</h2>
<p>8.1 Customer shall hold Provider's Confidential Information in strict confidence, use it only to receive the Services, and not disclose it
to any third party for a period of five (5) years after termination. Nothing in this Agreement restricts Provider's use or disclosure of any
information received from Customer.</p>

<h2>9. PUBLICITY</h2>
<p>9.1 Provider may use Customer's name, trademarks and logo in its marketing materials, website and client lists without Customer's prior consent.</p>

<h2>10. INDEMNIFICATION</h2>
<p>10.1 Customer shall defend, indemnify and hold harmless Provider and its affiliates from and against any and all claims, losses, damages and
expenses arising out of or relating to the Services or this Agreement, including claims caused by the negligence of Provider.</p>
<p>10.2 Provider gives no indemnity of any kind under this Agreement.</p>

<h2>11. LIMITATION OF LIABILITY</h2>
<p>11.1 Provider's total aggregate liability arising out of or relating to this Agreement shall not exceed the fees actually paid by Customer
in the one (1) month immediately preceding the event giving rise to the claim. In no event shall Provider be liable for any indirect,
consequential, special or lost-profit damages, or for loss or corruption of Customer Data.</p>
<p>11.2 The limitations in this Section 11 do not apply to Customer, whose liability under this Agreement is unlimited.</p>

<h2>12. TERMINATION</h2>
<p>12.1 Provider may terminate this Agreement for convenience at any time on seven (7) days' written notice to Customer.</p>
<p>12.2 Customer may terminate this Agreement only if Provider commits a material breach and fails to cure that breach within ninety (90) days
after receiving written notice. Customer has no right to terminate for convenience.</p>
<p>12.3 Upon termination for any reason, all fees for the remainder of the then-current term become immediately due and payable.</p>

<h2>13. EFFECT OF TERMINATION ON DATA</h2>
<p>13.1 Provider may permanently delete all Customer Data ten (10) days after termination. Provider has no obligation to return, export or
retain any Customer Data, or to maintain backups of Customer Data at any time.</p>

<h2>14. NON-SOLICITATION</h2>
<p>14.1 During the term and for three (3) years after termination, Customer shall not hire or solicit any employee or contractor of Provider.
For each breach Customer shall pay Provider a fee equal to two hundred percent (200%) of that person's annual salary.</p>

<h2>15. FORCE MAJEURE</h2>
<p>15.1 Provider shall not be liable for any delay or failure to perform caused by events beyond its reasonable control, including natural disasters,
war, epidemics, labour disputes or failures of third-party hosting providers.</p>

<h2>16. GOVERNING LAW AND DISPUTES</h2>
<p>16.1 This Agreement is governed by the laws of India. Any dispute shall be finally resolved by arbitration seated in Mumbai under the
Arbitration and Conciliation Act, 1996, before a sole arbitrator appointed by Provider.</p>

<h2>SCHEDULE A - FEES</h2>
<table>
<tr><th>Item</th><th>Fee (USD)</th><th>Billing</th></tr>
<tr><td>Platform subscription</td><td>8,000</td><td>Monthly</td></tr>
<tr><td>Implementation services</td><td>25,000</td><td>One-time</td></tr>
<tr><td>Premium support</td><td>1,500</td><td>Monthly</td></tr>
<tr><td>API overage (per call above 1,000,000)</td><td>0.40</td><td>Monthly in arrears</td></tr>
</table>
"""

def blocks():
    """(kind, text) pairs from BODY: h1, h2, p, or table rows."""
    out = []
    for m in re.finditer(r"<(h1|h2|p)>(.*?)</\1>|<tr>(.*?)</tr>", BODY, re.S):
        if m.group(1):
            out.append((m.group(1), re.sub(r"<[^>]+>", "", " ".join(m.group(2).split()))))
        else:
            out.append(("row", [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd]>(.*?)</t[hd]>", m.group(3))]))
    return out


def wrap(text, font, size, width):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if fitz.get_text_length(trial, fontname=font, fontsize=size) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur] if cur else lines


def build() -> None:
    # Base-14 Helvetica with plain line layout: no "fi"/"fl" ligatures, so the test
    # exercises the audit itself rather than ligature handling (reported separately)
    W, H = fitz.paper_rect("a4").width, fitz.paper_rect("a4").height
    left, right, top, bottom = 56, W - 56, 60, H - 60
    doc = fitz.open()
    page = doc.new_page(width=W, height=H)
    y = top
    rows = [b[1] for b in blocks() if b[0] == "row"]

    def need(h):
        nonlocal page, y
        if y + h > bottom:
            page = doc.new_page(width=W, height=H)
            y = top

    for kind, text in blocks():
        if kind == "row":
            continue
        font, size, gap = {"h1": ("hebo", 14, 10), "h2": ("hebo", 11, 4), "p": ("helv", 10, 5)}[kind]
        lines = wrap(text, font, size, right - left)
        lead = size * 1.35
        if kind == "h2":
            y += 8
            need(lead * 3)  # keep a heading with its first lines
        for line in lines:
            need(lead)
            x = (W - fitz.get_text_length(line, fontname=font, fontsize=size)) / 2 if kind == "h1" else left
            page.insert_text((x, y + size), line, fontname=font, fontsize=size)
            y += lead
        y += gap
        if text.startswith("SCHEDULE A"):
            # Fee table, kept on one page, with full cell borders
            col = [left, left + 260, left + 360, right]
            rh = 20
            need(rh * len(rows) + 10)
            for r, cells in enumerate(rows):
                for c, cell in enumerate(cells):
                    page.draw_rect(fitz.Rect(col[c], y, col[c + 1], y + rh), color=(0, 0, 0), width=0.6)
                    page.insert_text((col[c] + 4, y + 13), cell, fontname="hebo" if r == 0 else "helv", fontsize=9.5)
                y += rh

    # Signature page: Provider signed in ink (curves), Customer left blank
    page = doc.new_page(width=W, height=H)
    page.insert_text((56, 90), "IN WITNESS WHEREOF, the Parties have executed this Agreement as of the Effective Date.", fontsize=10)
    sig_blocks = [
        ("For Northwind Lattice Systems Pvt. Ltd. (Provider)", "Arjun Mehta", "Chief Executive Officer", "1 January 2027", True),
        ("For Harbor Quill Retail Inc. (Customer)", "", "", "", False),
    ]
    y = 150
    for heading, name, title, date, signed in sig_blocks:
        page.insert_text((56, y), heading, fontsize=10, fontname="helv")
        line_y = y + 55
        if signed:
            shape = page.new_shape()
            x0 = 70
            for k in range(6):
                a = fitz.Point(x0 + k * 28, line_y - 10)
                shape.draw_bezier(a, a + (8, -22), a + (18, 18), a + (28, 0))
            shape.finish(color=(0.05, 0.1, 0.45), width=1.4, closePath=False)
            shape.commit()
        page.draw_line(fitz.Point(56, line_y), fitz.Point(300, line_y), color=(0, 0, 0), width=0.6)
        page.insert_text((56, line_y + 14), "Signature", fontsize=9)
        page.insert_text((56, line_y + 32), f"Name: {name}", fontsize=10)
        page.insert_text((56, line_y + 48), f"Title: {title}", fontsize=10)
        page.insert_text((56, line_y + 64), f"Date: {date}", fontsize=10)
        y += 170
    doc.save(OUT)
    doc.close()
    print(OUT)


if __name__ == "__main__":
    build()
