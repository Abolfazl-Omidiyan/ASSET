import LegalShell, { LegalSection } from "@/components/legal/LegalShell";

export const metadata = {
  title: "Privacy Policy — ASSET AI",
};

export default function PrivacyPage() {
  return (
    <LegalShell
      eyebrow="Legal"
      title="Privacy Policy"
      intro="What ASSET stores about you, why it stores it, and how to get it back or delete it."
      siblings={[
        ["Terms of Service", "/terms"],
        ["About ASSET", "/about"],
      ]}
    >
      <LegalSection heading="What we store">
        <p>
          <strong className="text-foreground">Account:</strong> your name, email address, role and
          hashed password. Learners also have a proficiency level, goals and interests.
        </p>
        <p>
          <strong className="text-foreground">Learning record:</strong> every practice attempt you
          submit with its outcome, per-skill mastery scores with review dates, and short notes the
          agent keeps about what helped or did not.
        </p>
        <p>
          <strong className="text-foreground">Conversations:</strong> messages you exchange with the
          AI Companion and the structured exercises generated inside them.
        </p>
        <p>
          <strong className="text-foreground">Classes:</strong> if you join a class with a code, the
          teacher who owns it can see your name, attempts, accuracy and weakest skill for assignments
          they set. Other learners cannot.
        </p>
        <p>
          <strong className="text-foreground">Audit log:</strong> sensitive account actions — such as
          role changes, data export and account erasure — are recorded with a timestamp so misuse can
          be traced.
        </p>
      </LegalSection>

      <LegalSection heading="Why we store it">
        <p>
          The agent needs its memory to be useful: it adapts your exercises, decides what to revisit
          and answers “what should I practise today?”. Teachers see the same data aggregated for the
          classes they run. Nothing is used to target advertising.
        </p>
      </LegalSection>

      <LegalSection heading="Who else sees it">
        <p>
          Your messages and exercise content are sent to the language-model provider that powers the
          agent so it can generate a reply. We do not sell or trade your data, and we do not share it
          with advertisers.
        </p>
        <p>
          Aggregated, de-identified results may be reported in academic research about the platform.
          Individual learners are not identified.
        </p>
      </LegalSection>

      <LegalSection heading="Your controls">
        <p>
          <strong className="text-foreground">Download:</strong> the Settings tab of your dashboard
          exports everything ASSET holds about you as JSON.
        </p>
        <p>
          <strong className="text-foreground">Erase:</strong> the same tab deletes your account and
          its personal data immediately and irreversibly. Export first if you want a copy.
        </p>
        <p>
          <strong className="text-foreground">Correct:</strong> edit your profile — including your
          proficiency level — at any time from the Profile tab, where the change takes effect on the
          agent’s next reply.
        </p>
      </LegalSection>

      <LegalSection heading="Cookies and local storage">
        <p>
          ASSET sets a small cookie to remember your light or dark theme choice and your interface
          language, and stores your session tokens in your browser so you stay signed in. These are
          first-party only; there is no advertising or cross-site tracking.
        </p>
      </LegalSection>
    </LegalShell>
  );
}
