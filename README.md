# Appointment booking API for a Sarvam voice agent

This is a small Python backend a Sarvam AI phone agent can call during a conversation. It shows which appointment times are still free, and it saves a booking in Amazon DynamoDB.

The program does not create anything in your AWS account. You create one DynamoDB table yourself, after you have read the cost section below.

## What you will create in AWS

| Resource | What it is | What it costs if you follow this guide |
| --- | --- | --- |
| DynamoDB table named `Appointments` | The database that stores bookings | Covered by the DynamoDB always-free allowance when the settings below are used |
| IAM user `appointment-flask` | An identity used only by this program | Free |
| IAM policy `AppointmentsTableAccess` | A permission slip that lets that user touch only this table | Free |
| Access key for that user | A key and a secret the program sends to AWS | Free |

IAM is AWS's name for users and permissions.

You do not need a server, a load balancer, an API gateway, a Lambda function, S3, or RDS for this project. Those are separate services. This guide does not use them.

## Read this before you click anything in AWS

DynamoDB's always-free allowance, per AWS account and per region, is:

- 25 read capacity units
- 25 write capacity units
- 25 GB of storage

That allowance applies to **provisioned** capacity and the **DynamoDB Standard** table class. It does not expire with the 12-month trial. AWS documents it on the [DynamoDB pricing page](https://aws.amazon.com/dynamodb/pricing/).

This project asks you to create the table with **1** read unit and **1** write unit. One unit is enough for this appointment demo, and it sits inside the 25 free units. A one-hour slot is a tiny row, far under 1 KB.

A new AWS account is placed on the Free plan. That plan is built so you are not charged. It ends after 6 months, or earlier if the signup credits are used up. When it ends, AWS closes the account and later deletes its data. Staying inside the always-free DynamoDB limits avoids using those credits on this table. If you already have an older AWS account, you can still create this table. The same 25 read units, 25 write units, and 25 GB allowance applies there too.

AWS can change prices and the signup screens. Before you create the table, the console shows the capacity you selected. Leave the page if it asks you to turn on a feature this guide does not name.

Settings that can use credits or create a bill, so leave them off or do not choose them:

- **On-demand** capacity. The free read/write units apply to provisioned capacity. On-demand is billed per request.
- Table class **Standard-Infrequent Access**. Choose **DynamoDB Standard**.
- Auto scaling. It can raise capacity later. Set read and write capacity to 1 and leave auto scaling off.
- Point-in-time recovery, also called continuous backups.
- On-demand backups.
- DynamoDB Streams.
- Global tables, which copy data to a second region.
- A customer-managed encryption key. Keep the default, "Owned by Amazon DynamoDB". A key you manage uses AWS KMS, which is a different service.
- Warm throughput, if you see it. Leave the default that does not reserve extra capacity.
- Any second region.

Data sent out of AWS includes a free 1 GB each month. These API replies are a few hundred bytes. Normal testing stays inside that.

Checking the Billing page in the console is free. This guide does not create budgets, alarms, or extra notification topics.

## Project structure

```text
app.py                 HTTP routes
slots.py               Working hours, validation, and booking rules
db.py                  DynamoDB connection and conditional save
requirements.txt       Libraries needed to run the API
requirements-dev.txt   Those libraries, plus test tools
.env.example           Template for your local settings
.gitignore             Keeps the real .env file out of git
pytest.ini             Lets the tests import the app
tests/conftest.py      Builds a fake DynamoDB table for tests
tests/test_api.py      Checks both APIs without an AWS account
README.md              This guide
AGENT/                 Already in the folder. This project does not use it.
```

`slots.py` decides whether a date, time, name, and phone number are acceptable. `db.py` is the only file that contacts AWS. `app.py` turns those results into JSON.

## How a booking is stored

The table name is `Appointments`.

| Attribute | DynamoDB type | Role |
| --- | --- | --- |
| `date` | String | Partition key. Example: `2026-12-02` |
| `time` | String | Sort key. Example: `14:00` |
| `customer_name` | String | Person who booked |
| `phone_number` | String | 10-digit mobile number |
| `status` | String | `booked` or `cancelled` |
| `booking_id` | String | Unique id, for example `APT-A1B2C3D4` |
| `created_at` | String | Time the row was saved, in India time |

The partition key is `date`. All appointments on the same day are stored together, so the free-slot API can read one day with a single query.

The sort key is `time`. DynamoDB allows only one row for a given date and time. A second row for `2026-12-02` at `14:00` cannot be stored.

The save also uses a conditional write. DynamoDB accepts it only when:

- no row exists for that date and time, or
- the existing row has `status` equal to `cancelled`

The check is part of the write. If two callers request `14:00` together, one write is stored and the other is rejected. The API does not treat the appointment as booked until that write succeeds.

There is no second index. These two APIs only look up slots by date and time. An extra index would consume more of the free read and write allowance.

No cancel API is included. To free a slot, open that row in the AWS console and change `status` to exactly `cancelled`, or delete the row. The next booking of that time replaces a cancelled row.

Working hours are 10:00 to 18:00, India time (`Asia/Kolkata`). Start times are:

`10:00`, `11:00`, `12:00`, `13:00`, `14:00`, `15:00`, `16:00`, `17:00`

The 17:00 appointment ends at 18:00. A slot is offered until its start time. After 14:00, the 14:00 slot is no longer offered.

Booking ids are random, not `APT-1001`, `APT-1002`, and so on. A sequential number would need another database write. A random id is unique without that extra write.

## 1. Create or open your AWS account

1. Open [https://aws.amazon.com/free/](https://aws.amazon.com/free/).
2. If you already have an account, choose **Sign in** and stop at the console. Continue at the next section.
3. If you do not have an account, choose **Create a free account** and use an email address you can open.
4. Stay on the **Free plan** when AWS asks how you want to start. The Free plan is designed not to charge you. It lasts up to 6 months.
5. Finish the identity checks AWS shows. Some people are asked for a phone number or a payment card. That check is from AWS, not from this project.
6. When the console opens, you are signed in. The console is the website at [https://console.aws.amazon.com/](https://console.aws.amazon.com/).

The account name in the top-right is your login. Do not create access keys for that root login. The program gets its own IAM user later. A root key would have permission to change the whole account.

## 2. Choose the region, then open DynamoDB

AWS splits services into regions. A table created in Mumbai does not appear in another region. This program and the table must use the same region.

1. In the top-right of the console, open the region menu. It sits to the left of your account name.
2. Choose **Asia Pacific (Mumbai)**. Its code is `ap-south-1`. Mumbai is a reasonable choice for callers in India.
3. Use the search box at the top of the console and type `DynamoDB`.
4. Open **DynamoDB**. You should see the DynamoDB service page, still showing Mumbai in the top-right.

If you pick a different region, use that region's code in the IAM policy and in `.env` as well. Create the table in one region only.

## 3. Create the Appointments table

1. Choose **Create table**.
2. Table name: `Appointments`. The capital A matters. The program looks for this exact name.
3. Partition key: `date`. Type: **String**.
4. Turn on the sort key. Sort key: `time`. Type: **String**.
5. Open the custom or advanced table settings. The short form often preselects on-demand capacity, and this guide does not use that mode.
6. Table class: **DynamoDB Standard**.
7. Capacity mode: **Provisioned**.
8. Read capacity: `1`.
9. Write capacity: `1`.
10. Turn **off** auto scaling for reads and for writes.
11. Do not add a secondary index.
12. Encryption: leave **Owned by Amazon DynamoDB**.
13. Leave point-in-time recovery off, streams off, and deletion protection off. Deletion protection is free, but off lets you delete a practice table later.
14. Choose **Create table**.

Wait until the table status is **Active**. That usually takes under a minute. You are not charged a separate creation fee for doing this.

The partition key and sort key cannot be renamed later. If they are mistyped, delete this empty table and create it again. Deleting an empty practice table does not create another AWS service.

## 4. Find your 12-digit account ID

1. In the top-right, choose your account name.
2. Copy the **Account ID**. It is 12 digits, for example `123456789012`.

You will paste it into the permission policy. This is not a secret key, but it does identify your account, so it does not belong in a public git repository.

## 5. Create the permission policy

A policy is a short JSON document that says what is allowed.

1. In the top search box, type `IAM` and open **IAM**. IAM is global. It will not show a region, and that is expected.
2. In the left menu, choose **Policies**, then **Create policy**.
3. Open the **JSON** tab and replace the sample with the policy below.
4. Replace `YOUR_ACCOUNT_ID` with your 12 digits. If your table is not in Mumbai, also replace `ap-south-1`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AppointmentsTableAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:PutItem",
        "dynamodb:Query",
        "dynamodb:DescribeTable"
      ],
      "Resource": "arn:aws:dynamodb:ap-south-1:YOUR_ACCOUNT_ID:table/Appointments"
    }
  ]
}
```

5. Choose **Next**.
6. Policy name: `AppointmentsTableAccess`.
7. Choose **Create policy**.

`PutItem` saves a booking. `Query` reads one date. `DescribeTable` lets the health check confirm the table is there. The resource line limits all three actions to this table in this region.

## 6. Create the IAM user and the access key

1. In IAM, choose **Users**, then **Create user**.
2. User name: `appointment-flask`.
3. Leave console access unchecked. This user is for the program. You still sign in to the website with your own email.
4. Choose **Next**.
5. Choose **Attach policies directly**.
6. Search for `AppointmentsTableAccess`, select it, and create the user.
7. Open the user `appointment-flask`.
8. Open the **Security credentials** tab.
9. Choose **Create access key**.
10. For the use case, choose the option for an application running outside AWS, or for local code. Confirm the recommendation AWS shows.
11. Create the key. AWS shows two values:
    - **Access key ID**, which looks like `AKIA...`
    - **Secret access key**, a long string shown once
12. Copy both into a temporary note on your computer. When you leave the page, AWS will not show the secret again. If you lose it, create a new key and disable the old one. Do not send either value in chat.

## 7. Configure the program

From the project folder:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Python 3.10 or newer is required. The tests for this project passed on Python 3.12. On this Mac, `python3` is 3.9, and the AWS library boto3 no longer publishes updates for 3.9. Python 3.12 is already installed. If `python3.12` is not found, run:

```bash
~/.local/bin/python3.12 -m venv .venv
```

Open `.env` in a text editor. Set:

- `AWS_REGION` to `ap-south-1`, or to the region you actually used
- `DYNAMODB_TABLE_NAME` to `Appointments`
- `AWS_ACCESS_KEY_ID` to the access key id
- `AWS_SECRET_ACCESS_KEY` to the secret access key

Leave `DYNAMODB_ENDPOINT_URL` empty. Leave `AWS_SESSION_TOKEN` empty for this IAM user. Leave `API_KEY` empty while you test on your own computer. Leave `FLASK_DEBUG` at `0`.

`.env` is listed in `.gitignore`. Git will not commit it. The example file has placeholders, not real keys.

## 8. Run the API and test the database connection

In the same terminal, with the virtual environment still active:

```bash
python app.py
```

You should see Flask listening on port **5050**. Port 5000 is a common Flask port, but on a Mac it is often taken by AirPlay Receiver. This project uses 5050 to avoid that. To use another port, change `PORT` in `.env`.

Open a second terminal and run:

```bash
curl http://127.0.0.1:5050/api/health
```

A working connection looks like this:

```json
{
  "success": true,
  "table": "Appointments",
  "region": "ap-south-1",
  "status": "ACTIVE",
  "message": "Connected to DynamoDB successfully"
}
```

If `success` is false, read `error` and `message`. Common causes:

| `error` | What to fix |
| --- | --- |
| `configuration_error` | `AWS_REGION` is missing in `.env`. Restart `python app.py` after saving the file. |
| `missing_credentials` | The access key or secret key line is empty. |
| `invalid_credentials` | The key was copied with a space, or the secret belongs to a different access key. |
| `table_not_found` | The table name differs, or the console region and `AWS_REGION` differ. |
| `access_denied` | The policy is not attached, or the account ID or region inside the policy does not match the table. |
| `database_unreachable` | The laptop is offline, or `DYNAMODB_ENDPOINT_URL` is set by mistake. |

Stop the server with Control+C when you are finished.

## 9. Test both APIs in Postman

Start `python app.py` again. In Postman:

### Check free slots

1. New request.
2. Method: **GET**.
3. URL: `http://127.0.0.1:5050/api/available-slots`
4. Open the **Params** tab.
5. Add key `date` and value `2026-12-02`. Use a date that is today or later.
6. Send.

A free day looks like this:

```json
{
  "success": true,
  "date": "2026-12-02",
  "available_slots": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"],
  "available_slots_text": "10:00, 11:00, 12:00, 13:00, 14:00, 15:00, 16:00, 17:00",
  "message": "Available slots retrieved successfully"
}
```

`available_slots_text` is the same times in one sentence, which is easier for the voice agent to read aloud. `available_slots` is the list your instructions can check.

### Book a slot

1. New request.
2. Method: **POST**.
3. URL: `http://127.0.0.1:5050/api/book-appointment`
4. Body tab: **raw** and **JSON**.
5. Paste:

```json
{
  "customer_name": "Rahul",
  "phone_number": "9876543210",
  "date": "2026-12-02",
  "time": "14:00"
}
```

6. Send.

A saved booking returns HTTP 200:

```json
{
  "success": true,
  "booking_id": "APT-A1B2C3D4",
  "customer_name": "Rahul",
  "date": "2026-12-02",
  "time": "14:00",
  "message": "Appointment booked successfully"
}
```

Your `booking_id` will differ. Send the same request again. The second response is HTTP 409:

```json
{
  "success": false,
  "error": "slot_already_booked",
  "message": "That time is already booked. Please choose a different slot."
}
```

Call the free-slot API again. `14:00` is gone from the list.

### Error examples

| Situation | HTTP status | `error` |
| --- | --- | --- |
| Date omitted | 400 | `missing_fields` |
| Date written as `02-12-2026` | 400 | `invalid_date` |
| Date before today in India | 400 | `past_date` |
| Time is `18:00` or `2 PM` | 400 | `invalid_time` |
| Time today that already started | 400 | `time_in_past` |
| Name missing or not letters | 400 | `invalid_name` |
| Phone is not a 10-digit Indian mobile | 400 | `invalid_phone` |
| Body is not JSON | 400 | `invalid_json` |
| Slot already booked | 409 | `slot_already_booked` |
| DynamoDB or IAM problem | 503 | one of the health-check codes above |
| Unexpected crash | 500 | `server_error` |

Accepted phone forms are `9876543210`, `+91 9876543210`, and `09876543210`. The stored value is the 10 digits. The first digit must be 6, 7, 8, or 9.

The same terminal commands, without Postman:

```bash
curl "http://127.0.0.1:5050/api/available-slots?date=2026-12-02"

curl -X POST http://127.0.0.1:5050/api/book-appointment \
  -H "Content-Type: application/json" \
  -d '{"customer_name":"Rahul","phone_number":"9876543210","date":"2026-12-02","time":"14:00"}'
```

### Optional API key

Before any public address points at your laptop, set `API_KEY` in `.env` to a long random string and restart the server. Postman must then send a header:

`X-API-Key: the-same-string`

While `API_KEY` is empty, the API is open to any program on your computer. It is still bound to `127.0.0.1`, so other computers on the network cannot open it directly.

## 10. Run the automated tests

The tests use a fake DynamoDB. They do not use your AWS keys and do not create a table.

```bash
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## 11. Look at rows in the AWS console

1. Open DynamoDB. Confirm the top-right still says **Asia Pacific (Mumbai)**, or whichever region you used.
2. Choose **Tables**, then **Appointments**.
3. Choose **Explore table items**.
4. Choose **Run** or **Scan** to list the rows.

You will see `date`, `time`, `customer_name`, `phone_number`, `status`, `booking_id`, and `created_at`. Phone numbers are personal data. The IAM user can write and query this table, so treat the secret key like a password.

To make a slot bookable again, change that row's `status` to `cancelled` and save the item. You can also delete the item. The next successful booking of that time writes a new `booking_id`.

## 12. Connect the APIs to Sarvam

Sarvam's servers cannot call `http://127.0.0.1`. Your laptop needs a public HTTPS address. The usual local tool is [ngrok](https://ngrok.com/). ngrok is not an AWS service. Its free plan can show a temporary HTTPS address to your laptop. That address changes when you restart the free tunnel.

1. Set `API_KEY` in `.env` and restart `python app.py`.
2. In another terminal, run `ngrok http 5050`.
3. Copy the `https://` address ngrok prints. Below, it is called `https://YOUR-HOST`.
4. Keep Flask debug off.

If the API later moves behind a firewall, Sarvam documents these source addresses for allowlisting: `4.213.167.70` and `35.154.84.150`. ngrok on your laptop does not need that allowlist.

In the Sarvam dashboard, add an API tool. The screen matches **Configure HTTP Tool**: name and description, then the HTTP call, then the words sent back to the agent. Set **When should this tool run?** to **During conversation**.

Paste a cURL command into **Paste it to auto-fill the form** if you want the method, URL, and body filled in. Then replace the sample date, time, name, and phone with values the agent collects on the call. A fixed sample date would check the same day on every call.

Where the form asks who supplies a value, choose the agent, the model, or a dynamic value. Each parameter needs a description so the agent knows the format.

### Tool: check available slots

| Field | Value |
| --- | --- |
| API name | `check_available_slots` |
| Method | `GET` |
| URL | `https://YOUR-HOST/api/available-slots` |
| Parameter | Query parameter `date` |
| Header | `X-API-Key: your key`, if you set `API_KEY`. In Auth, you can use Sarvam's API key secret instead of typing the key into the tool. |
| Response fields to give the agent | `available_slots`, `available_slots_text`, `date`, `message`, `success` |

Description to paste:

```text
Fetch open appointment slots for a given date, so the agent can offer real availability and never invent it. Call this after the caller says which day they want. Pass date as YYYY-MM-DD. Convert spoken dates yourself. For example, 2 December 2026 becomes 2026-12-02. Read available_slots_text to the caller. Offer only times that appear in available_slots.
```

Parameter `date`:

```text
Appointment date in YYYY-MM-DD. Example: 2026-12-02.
```

cURL you can paste, then change the host:

```bash
curl --request GET \
  --url 'https://YOUR-HOST/api/available-slots?date=2026-12-02' \
  --header 'Accept: application/json' \
  --header 'X-API-Key: YOUR_API_KEY'
```

Response text to paste in step 3. Type `@` and pick each field instead of typing the braces if the box offers a picker:

```text
success is {{success}}. {{message}} Free times on {{date}}: {{available_slots_text}}. Only offer these times: {{available_slots}}. Do not invent a time.
```

Successful response:

```json
{
  "success": true,
  "date": "2026-12-02",
  "available_slots": ["10:00", "11:00", "14:00", "15:00"],
  "available_slots_text": "10:00, 11:00, 14:00, 15:00",
  "message": "Available slots retrieved successfully"
}
```

Error response:

```json
{
  "success": false,
  "error": "past_date",
  "message": "That date is in the past. Please choose today or a future date."
}
```

In **Advanced**, set the maximum wait to 8 seconds. If the tool fails, use a line such as: "I could not reach the appointment calendar. I will not guess the free times."

Save `date`, `available_slots_text`, and `success` into agent variables if the form has **Save reply into variables**.

### Tool: book appointment

| Field | Value |
| --- | --- |
| API name | `book_appointment` |
| Method | `POST` |
| URL | `https://YOUR-HOST/api/book-appointment` |
| Header | `Content-Type: application/json` |
| Header | `X-API-Key: your key`, if set |
| Body | JSON below |
| Response fields to give the agent | `success`, `booking_id`, `date`, `time`, `customer_name`, `message` |

Description to paste:

```text
Book one appointment after the caller has chosen a free slot. Call check_available_slots first and offer only a returned time. Send customer_name, a 10-digit Indian mobile phone_number, date as YYYY-MM-DD, and time as 24-hour HH:MM, such as 14:00 for 2 PM. Confirm the appointment to the caller only when success is true and booking_id is present. If this tool fails, do not invent a booking id. Ask the caller to pick another time and check the slots again.
```

JSON body. The four values must be the ones collected on the call, not these samples:

```json
{
  "customer_name": "Rahul",
  "phone_number": "9876543210",
  "date": "2026-12-02",
  "time": "14:00"
}
```

cURL:

```bash
curl --request POST \
  --url 'https://YOUR-HOST/api/book-appointment' \
  --header 'Content-Type: application/json' \
  --header 'X-API-Key: YOUR_API_KEY' \
  --data '{
    "customer_name": "Rahul",
    "phone_number": "9876543210",
    "date": "2026-12-02",
    "time": "14:00"
  }'
```

Response text for step 3:

```text
success is {{success}}. {{message}} Booking id {{booking_id}} for {{customer_name}} on {{date}} at {{time}}. If success is not true, or booking_id is empty, tell the caller the appointment was not booked.
```

Successful response:

```json
{
  "success": true,
  "booking_id": "APT-A1B2C3D4",
  "customer_name": "Rahul",
  "date": "2026-12-02",
  "time": "14:00",
  "message": "Appointment booked successfully"
}
```

Error response:

```json
{
  "success": false,
  "error": "slot_already_booked",
  "message": "That time is already booked. Please choose a different slot."
}
```

Failure line for Advanced: "I could not complete the booking, so I am not confirming it. Let me check the free times again."

Save `booking_id`, `date`, `time`, and `success` into agent variables.

Use Sarvam's **Test** or **Send** button on each tool before a phone call. The health URL can be tested in a browser or with curl, but the agent only needs the two tools above.

### Words to add to the agent instructions

```text
You book appointments by calling tools. You never invent a free time or a booking id.

When the caller names a day, call check_available_slots with that date in YYYY-MM-DD.
Read available_slots_text to the caller. Offer only times present in available_slots.
If the list is empty, say that day is full and ask for another date.

After the caller picks a time, collect their name and 10-digit mobile number.
Call book_appointment once.
Say the appointment is booked only if that tool returns success true and a booking_id.
Then say the booking id, the date, and the time.
If the tool fails or success is false, do not confirm a booking. Call check_available_slots again and offer the updated list.
```

A request from the caller is not a booking. The booking exists only after `book_appointment` returns `success: true`.

## Stop or delete the practice setup

Stopping `python app.py` does not change AWS. The table remains, using 1 of your 25 free read units and 1 of your 25 free write units in that region.

To remove the practice setup:

1. In DynamoDB, in the same region, delete the `Appointments` table. This deletes the bookings.
2. In IAM, disable or delete the access key for `appointment-flask`, then delete that user.
3. Delete the `AppointmentsTableAccess` policy.
4. Delete the `.env` file on your computer, or remove the secret from it.

Deleting these does not close your AWS account.
