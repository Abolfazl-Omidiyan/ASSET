import LegalShell, { LegalSection } from "@/components/legal/LegalShell";

export const metadata = {
  title: "Terms of Service — ASSET AI",
};

export default function TermsPage() {
  return (
    <LegalShell
      eyebrow="Legal"
      title="Terms of Service"
      intro="These terms cover your use of ASSET AI. By creating an account or opening a shared link, you agree to them."
      siblings={[
        ["Privacy Policy", "/privacy"],
        ["About ASSET", "/about"],
      ]}
    >
      <LegalSection heading="Using ASSET">
        <p>
          ASSET provides AI-generated language learning content, AI tutoring conversations, class
          management and progress tracking. AI output can be wrong or awkward; content is offered
          for practice, not as certified instruction.
        </p>
        <p>
          Teacher accounts may generate and publish material. Publishing makes a module reachable
          by anyone who holds the share link, so only publish what you are comfortable sharing.
        </p>
      </LegalSection>

      <LegalSection heading="Your account">
        <p>
          You are responsible for keeping your credentials private and for activity under your
          account. Give accurate information at signup, and tell us if you believe your account has
          been accessed by someone else.
        </p>
        <p>
          You can export everything stored about you or erase your account at any time from the
          Settings tab of your dashboard.
        </p>
      </LegalSection>

      <LegalSection heading="Acceptable use">
        <p>
          Keep the community respectful. Do not use the platform to harass anyone, to submit work
          that is not yours where authorship matters, to attempt to extract another user’s data, or
          to probe or overload the service.
        </p>
        <p>
          Accounts that misuse generation tools or violate these standards may be suspended. Where
          practical we will tell you why.
        </p>
      </LegalSection>

      <LegalSection heading="Content and ownership">
        <p>
          You keep ownership of the prompts and material you bring. Generated modules may be used
          and adapted within the platform. Research publication using aggregated, de-identified
          data is described in the Privacy Policy.
        </p>
      </LegalSection>

      <LegalSection heading="Changes">
        <p>
          The service is under active development and features may change. Material changes to these
          terms will be reflected on this page.
        </p>
      </LegalSection>
    </LegalShell>
  );
}
