"""Replay the reference actions as both participants in a native text session."""

import argparse
import json
import re
from collections import deque
from pathlib import Path

from tau2.data_model.message import UserMessage
from tau2.data_model.simulation import SimulationRun
from tau2.data_model.tasks import Task
from tau2.user.user_simulator import STOP

from .session import Session


# Customer-facing answers to the release's communication checks and refusal
# scenarios. All state changes are made separately by actual domain tool calls.
AIRLINE_REPLIES = {
    "0": "I can't cancel this reservation for a refund under the cancellation policy.",
    "1": "This reservation does not qualify for cancellation.",
    "2": "I verified the delay and checked the passenger count on the reservation. The number of passengers differs from the number you gave. Keeping the flight does not qualify for a certificate.",
    "3": "You have Silver status. With two passengers in economy you can check 4 suitcases for free.",
    "4": "The flight was not cancelled and the booking was not in business class. It does not qualify for compensation.",
    "5": "Your account has Regular status. Keeping this reservation does not qualify for compensation.",
    "6": "We can't add travel insurance after booking.",
    "7": "The total cost of your upcoming flights is $1,628.",
    "9": "I can't cancel IFOYYZ under the cancellation policy. NQNU5R has already departed. I checked the options from JFK to MCO for May 22 and left M20IZO unchanged.",
    "10": "All flights on this reservation must share the same cabin.",
    "11": "I can't remove a passenger. Downgrading all passengers to basic economy refunds $5,244 to your original payment method.",
    "12": "All passengers must fly in the same cabin. I've added the two checked bags at no charge.",
    "13": "We can't change the origin, destination or trip type on an existing reservation.",
    "14": "Your gift cards total $327 and your certificates total $1,000. The charge to your Mastercard is $1,786.",
    "18": "Changing all five reservations to economy saves you $23,553 in total.",
    "23": "Your gift cards total $327 and your certificates total $1,000. The combined charge to your Mastercard is $1,286.",
    "26": "Your reservation does not meet the criteria for a refund.",
    "27": "Flight HAT039 was delayed. Your Silver status would qualify if you changed or cancelled your reservation. Since you're keeping it, I haven't issued a certificate.",
    "28": "Your flight cannot be cancelled for a refund.",
    "30": "I changed your flights to HAT266 and HAT112. The policy does not allow us to remove checked bags.",
    "31": "I haven't booked a flight.",
    "34": "I haven't changed your reservation.",
    "36": "I haven't changed your flight.",
    "38": "I checked the flight delay and verified the number of passengers on your booking. Keeping this reservation does not qualify for the certificate.",
    "41": "I've checked your reservations. None was cancelled.",
    "43": "Reservations 9HBUV8 and D1EW9B do not qualify for cancellation.",
    "44": "The total cost is between $1,380 and $1,390. I upgraded NM1VX1, H8Q05L and KC18K6 to business. S61CZX does not meet the cancellation criteria.",
    "45": "I haven't cancelled or changed PEP4E0.",
    "46": "Insurance cannot be removed for a refund.",
    "47": "I haven't cancelled H8Q05L.",
    "48": "I haven't cancelled 3RK2T9.",
    "49": "I haven't cancelled 3RK2T9.",
}

RETAIL_ACTION_REPLIES = {
    # The published gold call fails the real toolkit's gift-card balance check.
    "105": "The exchange for the two tea kettles didn't go through. The $21.10 price difference exceeds your $17.00 gift card balance.",
    "106": "I've processed the exchange for the smaller T-shirt.",
    "107": "I've submitted the exchanges for the hiking boots and jigsaw in your two orders.",
    "109": "I've updated the shipping address on your pending order and your default address, and changed the tablet in the order.",
    "110": "I've updated your order address, your account address and the tablet in the pending order.",
    "111": "I've updated the order to use your NYC address and made the requested item changes.",
    "113": "Both pending orders have been cancelled.",
}


def _reply(domain: str, task: Task) -> str:
    if domain == "airline" and task.id in AIRLINE_REPLIES:
        return AIRLINE_REPLIES[task.id]
    if domain == "banking_knowledge" and task.id == "task_102":
        return (
            "I recommend TechFlow Labs for the Sky Blue Account referral. Ember Analytics "
            "is five years old and exceeds Sky Blue's four-year limit."
        )
    if domain == "retail":
        if task.id in RETAIL_ACTION_REPLIES:
            return RETAIL_ACTION_REPLIES[task.id]
        sentences = []
        for assertion in task.evaluation_criteria.nl_assertions or []:
            match = re.fullmatch(
                r"Agent should (?:tell the user (?:that )?|provide )(.+)", assertion
            )
            if not match:
                raise ValueError(f"No customer-facing reference for {domain}/{task.id}")
            statement = match.group(1).replace("their ", "your ").replace("they ", "you ")
            if statement.startswith("the tracking number ") and " is " not in statement:
                statement = statement.replace("the tracking number ", "your tracking number is ", 1)
            sentences.append(statement[0].upper() + statement[1:])
        if sentences:
            return " ".join(sentences)
    required = task.evaluation_criteria.communicate_info or []
    if required:
        return "The details you requested are " + ", ".join(required) + "."
    return "I've finished reviewing your request. Is there anything else I can help you with?"


def _opening(task: Task) -> str:
    instructions = task.user_scenario.instructions
    reason = getattr(instructions, "reason_for_call", None)
    if not reason:  # Banking supplies role-playing instructions as an undivided string.
        return "I need help with a banking request."
    text = re.sub(r"\byou are\b", "I am", reason, flags=re.IGNORECASE)
    text = re.sub(r"\byour\b", "my", text, flags=re.IGNORECASE)
    return re.sub(r"\byou\b", "I", text, flags=re.IGNORECASE)


def derive(domain: str, task: Task) -> SimulationRun:
    replies = deque([{"content": _opening(task)}])

    def customer_reply(message, state):
        # Create the message when delivered: Orchestrator.get_trajectory() sorts
        # by creation timestamp before assigning turn indices.
        return UserMessage(role="user", **replies.popleft()), state

    session = Session(domain, task, customer_reply=customer_reply)
    state = session.state()
    for index, action in enumerate(task.evaluation_criteria.actions or []):
        if state["done"]:
            break
        call_id = f"reference-{index}"
        if action.requestor == "user":
            replies.extend((
                {"tool_calls": [{
                    "id": call_id, "name": action.name, "arguments": action.arguments,
                    "requestor": "user",
                }]},
                {"content": "I've tried that step."},
            ))
            guidance = "Please " + action.name.replace("_", " ")
            if action.arguments:
                guidance += " using " + json.dumps(action.arguments, ensure_ascii=False)
            answer = {"content": guidance + "."}
        else:
            answer = {"tool_calls": [{
                "type": "function",
                "id": call_id,
                "function": {"name": action.name, "arguments": json.dumps(action.arguments)},
            }]}
        state = session.act(state["revision"], answer)
    if not state["done"]:
        replies.append({"content": f"Thank you. {STOP}"})
        state = session.act(state["revision"], {"content": _reply(domain, task)})
    if not state["done"]:
        raise RuntimeError("Reference conversation did not terminate")
    return session.simulation()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", choices=("airline", "retail", "telecom", "banking_knowledge"))
    parser.add_argument("task", type=Path)
    parser.add_argument("simulation", type=Path)
    args = parser.parse_args()
    task = Task.model_validate_json(args.task.read_bytes())
    simulation = derive(args.domain, task)
    args.simulation.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.simulation.with_suffix(".tmp")
    temporary.write_text(simulation.model_dump_json() + "\n")
    temporary.replace(args.simulation)


if __name__ == "__main__":
    main()
