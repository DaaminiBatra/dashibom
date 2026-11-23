# Apple Watch: "Korean Practice" shortcut (5 actions)

Say a sentence to your watch; it becomes a Korean lesson in Dashibom.

## Before you start
In Dashibom: **Settings → Make a new watch key → Copy key**. Keep it handy (shown once).
Shortcut address: `https://dashibom-api.onrender.com/capture/shortcut`

## Build it (iPhone → Shortcuts → + )
1. **Dictate Text**: tap *Language* → English (India).
2. **List**: items `Manager`, `Colleague`, `Friend`, `Sibling`, `Elder in family`, `Myself`.
3. **Choose from List**: prompt *Who were you talking to?*
4. **Get Contents of URL**
   * URL: the shortcut address
   * Method: POST
   * Headers: `X-Capture-Token` = your key
   * Request Body: JSON, Text field `text` = **Dictated Text**, Text field `relationship` = **Chosen Item**
5. **Show Result**: **Contents of URL**

Name it **Korean Practice** (Siri confused "Korean moment" with "movement"), open ⓘ, turn on **Show on Apple Watch**.

## Use it
"Hey Siri, run Korean Practice", speak, pick who it was. The lesson waits on Today.
Tip: if the app hasn't been opened for a while, the first run can take up to a minute
while the free server wakes up.

## Sharing with testers
Share → Copy iCloud Link. Each tester replaces the key in step 4 with their own.
