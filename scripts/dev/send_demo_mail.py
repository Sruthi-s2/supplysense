"""Send the demo documents to the Document inbox mailboxes through Mailpit (local test mail server).

    python scripts/dev/send_demo_mail.py <folder with the demo PDFs>

Mailpit catches every message on localhost:1025, whoever it is addressed to. The agents read only mail sent to
orders@<company>.supplysense.test (customer purchase orders) and invoices@<company>.supplysense.test (supplier bills).
"""

import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

COMPANY = "ember-roasters"
MAILS = [
    ("accounts@bluedoor.example", f"orders@{COMPANY}.supplysense.test", "Purchase order BD-1045",
     "Hello, please find our purchase order attached.", "PO_BD-1045_Blue_Door_Cafe.pdf"),
    ("orders@highland-coffee.example", f"invoices@{COMPANY}.supplysense.test", "Invoice HCG-2290",
     "Dear customer, our invoice is attached.", "Invoice_HCG-2290_Highland_Coffee_Growers.pdf"),
]


def main(folder: Path) -> None:
    with smtplib.SMTP("localhost", 1025) as smtp:
        for sender, to, subject, text, filename in MAILS:
            path = folder / filename
            if not path.exists():
                print(f"  ! {filename} not found in {folder}")
                continue
            message = EmailMessage()
            message["From"], message["To"], message["Subject"] = sender, to, subject
            message.set_content(text)
            message.add_attachment(path.read_bytes(), maintype="application", subtype="pdf", filename=filename)
            smtp.send_message(message)
            print(f"  + {subject} -> {to}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
