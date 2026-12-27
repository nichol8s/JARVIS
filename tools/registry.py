from dataclasses import dataclass
import inspect
from typing import Callable


class Refused(ValueError):
    """User-facing, sanitized reason for stopping a task."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable
    category: str
    risk: str = "low"
    confirm: bool = False
    model: bool = True

    def validate(self, args):
        if type(args) is not dict or set(args) - set(self.schema):
            raise Refused("Invalid tool parameters.")
        sig = inspect.signature(self.handler).parameters
        for key, rule in self.schema.items():
            param = sig.get(key)
            has_default = param is not None and param.default is not inspect.Parameter.empty
            if key not in args:
                if has_default:
                    args[key] = param.default
                    continue
                raise Refused("Invalid tool parameters.")
            value = args[key]
            if isinstance(rule, range):
                valid = type(value) is int and value in rule
            elif rule is bool:
                valid = type(value) is bool
            else:
                allow_empty = has_default and param.default == ""
                valid = (
                    type(value) is str
                    and value.isprintable()
                    and ((allow_empty and value == "") or 0 < len(value.strip()) <= 300)
                    and (rule is str or value in rule)
                )
            if not valid:
                raise Refused(f"Invalid {key} for {self.name}.")


class Registry(dict):
    def add(self, *args, **kwargs):
        tool = Tool(*args, **kwargs)
        self[tool.name] = tool

    def validate(self, plan, limit, model=False):
        if type(plan) is not list or not 1 <= len(plan) <= min(8, limit):
            raise Refused("The plan is empty or exceeds the step limit.")
        for step in plan:
            if type(step) is not dict or set(step) != {"tool", "arguments"}:
                raise Refused("Malformed action.")
            name = step["tool"]
            if (
                type(name) is not str
                or name not in self
                or (model and not self[name].model)
            ):
                raise Refused("That action isn't registered for this request.")
            self[name].validate(step["arguments"])
        return plan

    def catalog(self):
        return {
            t.name: [
                t.description,
                {
                    k: (
                        "string"
                        if rule is str
                        else "boolean"
                        if rule is bool
                        else f"integer {rule.start}..{rule.stop - 1}"
                        if isinstance(rule, range)
                        else list(rule)
                    )
                    for k, rule in t.schema.items()
                },
            ]
            for t in self.values()
            if t.model
        }


def step(tool, **arguments):
    return {"tool": tool, "arguments": arguments}
