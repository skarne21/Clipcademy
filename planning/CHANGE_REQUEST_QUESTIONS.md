# ClipCademy: Clarifying Questions for the Next Round of Changes

Fill in each **Answer:** line. For multiple choice, put an `x` in the box, e.g. `- [x]`. Leave a question blank if you're unsure, and we'll talk it through.

**Where the app is today, for context:**
- **Frontend:** plain JavaScript built with Vite (`web/src/platform/home.js`, `teach.js`, `class.js`). There's no React yet.
- **Auth:** teachers share one password and students type a 6-character class code. There are no user accounts, and student progress is tied to the browser.
- **Topics:** Gemini splits the notes into at most 4 topics. That's about 30 clips, roughly 6 minutes of generation and about $0.05 of ElevenLabs credit per clip.
- **Video:** one stick-figure template in Remotion (five scene types), voiced by ElevenLabs.

---

## 1. UVA Login

**1.1 Which login method?**
- [ ] UVA NetBadge (UVA's single sign-on; needs UVA ITS approval, which can take weeks)
- [ ] "Sign in with Google," limited to `@virginia.edu` accounts
- [ ] Not sure, recommend one

Answer: sign in with email passowrd but it has only @virginia.edu emails, email verificaito for signup and login

**1.2 Who logs in?**
- [ ] Teachers only
- [ ] Students only
- [ ] Both

Answer: both

**1.3 Do class codes stay as a second way for students to get in?**
- [ ] Yes
- [ ] No, login only

Answer: teachers should be able to make classes that students can join, and then each class can have differnt units(each unit should be one of the teacher upload stuff) so the same teacher doenst hav eto send the same class code for differnt units in the same class

**1.4 Is this UVA only, or should other schools be able to log in later?**
- [ ] UVA only
- [ ] Other schools later
- [ ] Other schools now

Answer: uva only

**1.5 With real student accounts, progress is tied to a named person, which brings in FERPA (the US student-records privacy law). Is that OK, or should students stay pseudonymous?**

Answer: thats ok
---

## 2. React Frontend

**2.1 How much should move to React?**
- [ ] Rewrite all three pages (home, teach, class)
- [ ] Only the new pages in React; keep the existing ones as they are
- [ ] Not sure, recommend one

Answer: all of it

**2.2 Is there a design to follow (Figma, screenshots, a site you like)? Add links, or say "propose one."**

Answer: Act as a Senior Frontend developer and take inspiratiom from ___

**2.3 A full rewrite means porting the browser tests in `web/e2e/`. Is that OK, and what's the deadline?**

Answer:

---

## 3. New Pages

### 3a. Feedback page
**Who fills it in?**
- [ ] Students
- [ ] Teachers
- [ ] Anyone
anyone

**Where should submissions go?**
- [ ] Our database (view in the app)
- [ ] An email to us
- [ ] A Google Form
database

**What fields? (rating, free text, screenshot, email, ...)**

Answer: rating text email

### 3b. Premium plan ("in progress")
**What should it be?**
- [ ] A "coming soon" page with a waitlist sign-up
- [ ] A pricing page with no payments yet
- [ ] Real payments (Stripe)
coming soon
**What's in Free and what's in Premium?**
more characters in premium more styles in premium, more credits for uploads in premium
| Feature | Free | Premium |
| --- | --- | --- |
| | | |
| | | |

**Price (if known):**

Answer: coming soon

### 3c. Walkthrough page
**What kind?**
- [ ] A static "how it works" page
- [ ] An interactive tour the first time someone uses the app
- [ ] A video walkthrough

**For whom?**
- [ ] Teachers
- [ ] Students
- [ ] Both

Answer:

### 3d. User review testimonials
**Do you have real quotes from people who agreed to be quoted (for example, alpha study participants)?** I won't write made-up reviews.
- [ ] Yes (paste them below with name, role and permission status)
- [ ] Not yet, hold the section or show "pilot results" instead

Answer:

---

## 4. "Accessibility from Chrome"

**4.1 What does this mean?**
- [ ] A Chrome extension (what would it do?)
- [ ] An installable web app (the "Install" button in Chrome)
- [ ] Accessibility for disabled users: screen readers, keyboard navigation, captions, contrast
- [ ] Something is broken in Chrome right now (describe it)
- [ ] Other:

Answer:

---

## 5. Teachers Choosing Topics

**5.1 What's the largest number of topics a teacher can enter?** Each topic adds about 7–8 clips, about $0.40 and roughly 1.5 minutes of generation.

Answer:

**5.2 Should the limit be different for Free and Premium?**

Answer:

**5.3 What does the "how to break it up" text box do?**
- [ ] Free-text instructions that Gemini follows (e.g. "one topic per chapter")
- [ ] The teacher types the topic names themselves
- [ ] Both

Answer:

**5.4 If the notes don't support the number the teacher picked, what should happen?**
- [ ] Refuse and tell the teacher why
- [ ] Make fewer topics and explain why
- [ ] Ask the teacher before generating

Answer:

---

## 6. Video Styles

### 6a. Background video
**What do you have in mind?** (e.g. split-screen gameplay like Minecraft parkour or Subway Surfers, nature footage, abstract motion) That kind of gameplay footage is copyrighted, so we'd need a licensed or self-made source.

Background idea:

Source for the footage:

### 6b. Types of visuals
**Which preset styles should a teacher be able to pick? (tick or add)**
- [ ] Stick figure (current)
- [ ] Whiteboard drawing
- [ ] Slides with narration
- [ ] Other:

Answer:

### 6c. Main characters
**Does each character get a different look, voice and writing style?**

Answer:

**Who picks the character?**
- [ ] Teacher
- [ ] Student
- [ ] Both

**Is it fixed for the whole course, or can it change per clip?**

Answer:

**Describe each character (personality, catchphrases, voice):**

| Character | Personality | Voice / catchphrases | Keep? |
| --- | --- | --- | --- |
| Nerd | | | |
| Jock | | | |
| Strict teacher | | | |
| Teen gangster ("whatsup cuh") | | | |
| Indian uncle | | | |

**6d. Business-risk check on the last two characters.** Schools and UVA are the buyers, and an accent or slang built on an ethnic or racial stereotype is the kind of thing that gets an ed-tech tool pulled after one parent complaint. Pick one:
- [ ] Keep them as written
- [ ] Recast them as personalities without the accent or ethnic coding (e.g. "chill older-brother type," "strict but caring uncle")
- [ ] Drop them

Answer:

---

## 7. App Review From a User's Point of View

**7.1 What does "get chat to analyze our app" mean?**
- [ ] Claude reviews the app now: walks through the teacher and student flows and writes up what's confusing
- [ ] A chat feature inside the app
- [ ] Other:

Answer:

**7.2 What does "add changes from teacher to student" mean?**
- [ ] Apply that review's fixes to both the teacher side and the student side
- [ ] A feature where a teacher's edits reach students who already started the class
- [ ] Other:

Answer:

---

## 8. Priorities and Timeline

**8.1 Rank the items (1 = first):**

| Item | Rank |
| --- | --- |
| UVA login | |
| React frontend | |
| Feedback page | |
| Premium plan page | |
| Walkthrough page | |
| Testimonials | |
| Chrome accessibility | |
| Teacher topic controls | |
| Video styles and characters | |
| User-point-of-view review | |

**8.2 Is there a date driving this (a pilot, a class, a demo)? When is it?**

Answer:

**8.3 Who builds what? (just you, or split across team members as in `planning/IMPLEMENTATION_WORK_SPLIT.md`)**

Answer:
