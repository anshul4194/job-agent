from pathlib import Path

from jobagent.models import Answer, Profile
from jobagent.profile_store import CompanyTier, company_tier, load_companies, read_yaml

ROOT = Path(__file__).resolve().parents[1]


def test_example_profile_is_valid():
    p = Profile(**read_yaml(ROOT / "examples" / "profile.example.yaml"))
    assert p.score_weights.total() == 100
    assert p.answer("willing_to_relocate") == "Yes"
    assert any(a.key == "expected_ctc_lpa" for a in p.missing_answers())


def test_answer_accepts_unquoted_yaml_values():
    assert Answer(key="k", question="q", value=True).value == "Yes"
    assert Answer(key="k", question="q", value=False).value == "No"
    assert Answer(key="k", question="q", value=60).value == "60"
    assert Answer(key="k", question="q", value=None).value is None


def test_companies_file_loads_and_matches():
    tiers = load_companies()
    assert len(tiers) > 50
    assert len({t.name for t in tiers}) == len(tiers), "duplicate company names"
    assert company_tier("Google India Pvt Ltd", tiers) == 1
    assert company_tier("Amazon Web Services", tiers) == 1
    assert company_tier("Unknown Startup", tiers) is None


def test_alias_matching():
    tiers = [CompanyTier(name="Meta", tier=1, aliases=["Facebook"])]
    assert company_tier("Facebook Inc.", tiers) == 1
    assert company_tier("", tiers) is None
