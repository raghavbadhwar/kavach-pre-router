import { expect, it } from "vitest";
import { assess, bindModelOpinion } from "../src/lib/kavach/decision";
import { fixtures } from "../src/lib/kavach/fixtures";
import { verify } from "../src/lib/kavach/verifier";

it("holds a dossier even when the model recommends proceeding", () => {
  const facts = assess(verify(fixtures.loan).checks);
  const opinion = bindModelOpinion({ recommendation: "PROCEED", evidenceIds: ["DSCR"] }, facts);
  expect(opinion).toMatchObject({ recommendation: "PROCEED", contradictsPolicy: true });
  expect(facts.disposition).toBe("HOLD");
});

it("abstains when a model invents or omits evidence", () => {
  const facts = assess(verify(fixtures.tender).checks);
  expect(bindModelOpinion({ recommendation: "HOLD", evidenceIds: ["INVENTED"] }, facts)).toBeNull();
  expect(bindModelOpinion({ recommendation: "HOLD", evidenceIds: [] }, facts)).toBeNull();
});
