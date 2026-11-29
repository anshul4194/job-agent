from jobagent.documents.naming import company_slug, document_name


def test_slug():
    assert company_slug("Goldman Sachs & Co.") == "Goldman_Sachs_Co"
    assert company_slug("Zoë/Labs") == "Zoe_Labs"
    assert company_slug("!!!") == "Company"


def test_first_and_repeat_names():
    p = "Anshul_Kandari_PM"
    assert document_name(p, "Google") == "Anshul_Kandari_PM_Google.pdf"
    taken = ["Anshul_Kandari_PM_Google.pdf"]
    assert document_name(p, "Google", taken) == "Anshul_Kandari_PM_Google_2.pdf"
    taken.append("anshul_kandari_pm_google_2.pdf")
    assert document_name(p, "Google", taken) == "Anshul_Kandari_PM_Google_3.pdf"


def test_cover_letter_name():
    assert document_name("A_B_PM", "Meta", kind="Cover_Letter") == "A_B_PM_Meta_Cover_Letter.pdf"
