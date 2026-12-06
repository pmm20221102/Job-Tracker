from unittest.mock import Mock

import pytest

from job_qa import JobQA
from job_qa_model import Criterion, ModelAnswer, ModelFinding, QueryPlan
from job_search import JobDocument, SearchHit


def doc(job_id, description, location="München"):
    return JobDocument(job_id, "Robotics Engineer", f"Company {job_id}", location, description)


def setup(plan, answer=None):
    model = Mock()
    model.parse_question.return_value = plan
    model.answer_question.return_value = answer or ModelAnswer("", ())
    search = Mock()
    search.keyword_search.return_value = []
    search.semantic_search.return_value = None
    return JobQA(":memory:", search=search, model_factory=Mock(return_value=model)), model, search


def test_hard_conditions_gate_candidates_and_exclusions_are_not_inferred():
    plan = QueryPlan(
        required=(Criterion("Python", ("Python",)),),
        preferred=(Criterion("ROS2", ("ROS2",)),),
        excluded=(Criterion("要求德语 C1", ("Deutsch C1",)),),
        queries=("Roboterwahrnehmung",),
    )
    qa, model, search = setup(plan, ModelAnswer(
        "先考虑岗位 [1]。",
        (ModelFinding(1, "Python 和 ROS 2 均有明确记录。", ("Python und ROS 2 erforderlich.",)),),
    ))
    question = "找需要 Python、最好用 ROS2 的岗位，排除要求德语 C1 的"
    docs = [
        doc(1, "Python und ROS 2 erforderlich."),
        doc(2, "Python erforderlich. Deutsch C1 erforderlich."),
        doc(3, "Java erforderlich."),
        doc(4, "Python erforderlich. German C1 is a plus."),
        doc(5, "Python is not required."),
    ]

    result = qa.ask(question, docs)

    eligible = search.semantic_search.call_args.args[0]
    assert {item.job_id for item in eligible} == {1, 4}
    original, parsed, sources = model.answer_question.call_args.args
    assert original == question and parsed == plan
    assert [source["job_id"] for source in sources] == [1, 4]
    assert sources[0]["unknown_exclusions"] == ["要求德语 C1"]
    assert result.recommendations[0].quotes == ("Python und ROS 2 erforderlich.",)
    assert result.answer == "先考虑岗位 [1]。"


def test_fabricated_job_and_quote_cannot_appear_in_results():
    plan = QueryPlan((), (), (), ("sensor fusion",))
    qa, _, search = setup(plan, ModelAnswer(
        "Apply to [99] and [1].",
        (
            ModelFinding(99, "Invented listing.", ("Sensor fusion and Python required.",)),
            ModelFinding(1, "Sensor fusion is mentioned.", ("Rust is required.", "Sensor fusion and Python required.")),
            ModelFinding(2, "Invented requirement.", ("Rust is mandatory.",)),
        ),
    ))
    search.keyword_search.return_value = [SearchHit(1, "", "keyword"), SearchHit(2, "", "keyword")]
    result = qa.ask("Which saved jobs mention sensor fusion?", [
        doc(1, "Sensor fusion and Python required."),
        doc(2, "Sensor fusion experience."),
    ])
    assert "[99]" not in result.answer and "[1]" in result.answer
    assert [(item.job_id, item.quotes) for item in result.recommendations] == [
        (1, ("Sensor fusion and Python required.",)),
    ]


def test_no_eligible_jobs_does_not_send_fake_matches_to_answer_model():
    plan = QueryPlan((Criterion("Python", ("Python",)),), (), (), ("robotics",))
    qa, model, search = setup(plan)
    result = qa.ask("需要 Python 的岗位", [doc(1, "Java ist erforderlich.")])
    assert not result.recommendations
    assert "没有" in result.answer
    model.answer_question.assert_not_called()
    search.semantic_search.assert_not_called()


def test_model_cannot_promote_a_preference_or_split_an_excluded_language_level():
    plan = QueryPlan(
        required=(
            Criterion("机器人感知", ("机器人", "感知")),
            Criterion("Python", ("Python",)),
            Criterion("ROS2", ("ROS2",)),
        ),
        preferred=(Criterion("优先使用 ROS2", ("ROS2",)),),
        excluded=(Criterion("要求德语 C1", ("德语", "C1")),),
        queries=("robotics perception",),
    )
    qa, model, _ = setup(plan, ModelAnswer(
        "看岗位 [1]。",
        (ModelFinding(1, "Python 是要求。", ("Python ist erforderlich.",)),),
    ))
    result = qa.ask("想找机器人感知岗位，必须用 Python，优先使用 ROS2，排除要求德语 C1 的岗位", [
        doc(1, "Python ist erforderlich. Deutsch B2 erforderlich."),
        doc(2, "Python ist erforderlich. Deutsch C1 erforderlich."),
    ])
    assert [item.text for item in result.criteria.required] == ["Python"]
    assert [source["job_id"] for source in model.answer_question.call_args.args[2]] == [1]
    assert [item.job_id for item in result.recommendations] == [1]


def test_wrong_model_aliases_optional_skills_and_other_office_do_not_pass():
    plan = QueryPlan(
        (Criterion("Python", ("Java",)), Criterion("Berlin", ("Munich",))), (), (), ("engineering",),
    )
    qa, model, _ = setup(plan, ModelAnswer(
        "Look at [1].",
        (ModelFinding(1, "Python is required.", ("Python required.",)),),
    ))
    result = qa.ask("Find roles in Berlin that must use Python.", [
        doc(1, "Python required.", "Berlin"),
        doc(2, "Python is a plus.", "Berlin"),
        doc(3, "Python required. The Berlin office has a separate team.", "Munich"),
        doc(4, "Java required.", "Berlin"),
    ])
    assert [source["job_id"] for source in model.answer_question.call_args.args[2]] == [1]
    assert [item.job_id for item in result.recommendations] == [1]


def test_valid_job_id_cannot_be_used_to_publish_fabricated_link_action_or_claim():
    qa, _, search = setup(QueryPlan((), (), (), ("engineering",)), ModelAnswer(
        "I applied at https://invalid.example for [1].",
        (ModelFinding(1, "Rust and daytime hours are guaranteed.", ("Python is not required.",)),),
    ))
    search.keyword_search.return_value = [SearchHit(1, "", "keyword")]
    result = qa.ask("Find engineering positions.", [doc(1, "Python is not required.")])
    assert result.recommendations[0].quotes == ("Python is not required.",)
    assert not result.recommendations[0].explanation
    assert "invalid.example" not in result.answer and "applied" not in result.answer


def test_exclusion_uncertainty_is_not_rewritten_as_a_confirmed_match():
    plan = QueryPlan(
        (Criterion("Python", ("Python",)),), (),
        (Criterion("要求德语 C1", ("Deutsch C1",)),), ("robotics",),
    )
    qa, model, _ = setup(plan, ModelAnswer(
        "该岗位 [1] 只要求德语 B2。",
        (ModelFinding(1, "该岗位 [1] 只要求德语 B2。", ("Python erforderlich.",)),),
    ))
    result = qa.ask("必须用 Python，排除要求德语 C1 的岗位", [
        doc(1, "Python erforderlich. Deutsch B2 erforderlich."),
    ])
    assert "Deutsch B2 erforderlich." in model.answer_question.call_args.args[2][0]["evidence"]
    assert result.recommendations[0].unknown_exclusions == ("要求德语 C1",)
    assert not result.recommendations[0].explanation
    assert "只要求" not in result.answer


def test_semantic_results_can_support_answer_if_no_exact_keywords():
    plan = QueryPlan((), (), (), ("multisensor perception",))
    qa, _, search = setup(plan, ModelAnswer(
        "This is the closest saved match [3].",
        (ModelFinding(3, "The role covers perception.", ("Kameras und LiDAR fusionieren.",)),),
    ))
    search.semantic_search.return_value = [SearchHit(3, "", "semantic")]
    phases = []
    result = qa.ask("Find a multisensor perception job.", [
        doc(3, "Kameras und LiDAR fusionieren."),
    ], on_progress=phases.append, on_plan=lambda parsed: phases.append(parsed))
    assert [item.job_id for item in result.recommendations] == [3]
    assert phases == ["parse", plan, "retrieve", "answer"]


def test_search_snippet_ellipsis_is_not_accepted_as_verbatim_quote():
    plan = QueryPlan((), (), (), ("sensor fusion",))
    qa, _, search = setup(plan, ModelAnswer(
        "See [1].",
        (ModelFinding(1, "The whole sentence says this.", ("Sensor fusion … with Python",)),),
    ))
    search.keyword_search.return_value = [
        SearchHit(1, "Sensor fusion … with Python", "keyword"),
    ]
    result = qa.ask("Find sensor fusion roles.", [
        doc(1, "Sensor fusion is a core competency. Build tools with Python."),
    ])
    assert not result.recommendations


def test_cancel_after_parsing_does_not_start_retrieval():
    qa, model, search = setup(QueryPlan((), (), (), ("robotics",)))
    cancelled = False

    def parse(_):
        nonlocal cancelled
        cancelled = True
        return QueryPlan((), (), (), ("robotics",))

    model.parse_question.side_effect = parse
    with pytest.raises(InterruptedError):
        qa.ask("Find robotics positions.", [doc(1, "Robotik")], is_current=lambda: not cancelled)
    search.keyword_search.assert_not_called()
