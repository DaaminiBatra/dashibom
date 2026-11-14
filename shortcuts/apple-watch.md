# Apple Watch: "Korean moment" shortcut

Lets you say a sentence to your watch and have it turned into a Korean lesson.
Takes about 5 minutes to set up on your iPhone. The shortcut syncs to the watch.

## 1. Get your key
In Dashibom: **Settings → Make a new watch key**. Copy the key and the shortcut address.

## 2. Build the shortcut (iPhone → Shortcuts app → +)
Add these actions in order:

1. **Dictate Text** (language: English (India)). This is what you'll say.
2. **Choose from Menu** with prompt "Who were you talking to?" and items:
   `Manager`, `Colleague`, `Friend`, `Sibling`, `Elder in family`, `Myself`.
   Under each item add a **Text** action with the matching value:
   `manager`, `colleague`, `friend`, `sibling`, `family_elder`, `self`.
3. **Get Contents of URL**
   * URL: the shortcut address from Settings (ends in `/capture/shortcut`)
   * Method: **POST**
   * Headers: `X-Capture-Token` = your key
   * Request Body: **JSON** with
     * `text` = *Dictated Text*
     * `relationship` = *Menu Result*
4. **Get Dictionary Value** for key `message` from *Contents of URL*.
5. **Show Result** (Dictionary Value).

Name it **Korean moment**, then open its settings (ⓘ) and turn on **Show on Apple Watch**.

## 3. Use it
Raise your wrist and say "Hey Siri, Korean moment", or add it as a watch-face complication.
Speak the sentence, pick who you were talking to, and the Korean appears on your watch.
It also waits on the Today screen for you to add to your cards.

## Sharing with testers
Once it works, tap Share → Copy iCloud Link and send it to testers. Each tester pastes
their *own* key from their Settings when they add it.
