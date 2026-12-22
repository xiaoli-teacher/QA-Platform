"""模型汇总：alembic env 只需 import 本模块即可发现全部表。

新增领域模型后在这里加一行。
"""
from .user import User  # noqa: F401
from .dataset import CaseDataset  # noqa: F401
from .project import Project  # noqa: F401
from .case import ApiCase  # noqa: F401
from .run_record import RunRecord  # noqa: F401
from .env_var import EnvVar  # noqa: F401
from .batch_run import BatchRun  # noqa: F401
from .task_schedule import TaskSchedule  # noqa: F401
from .script import Script, ScriptRun  # noqa: F401
from .doc_import import DocImport  # noqa: F401
from .protocol import ProtocolCase, ProtocolRun  # noqa: F401
from .unit_test import UnitTestCase, UnitTestRun  # noqa: F401
from .knowledge import AiRun, DocGenerationContext, KnowledgeDocument, TestSkill  # noqa: F401
from .regression import BatchCaseSnapshot, BatchExecution, BatchReplay, BatchStep, RegressionSuite, ScheduleSuite  # noqa: F401
from .environment import BatchTarget, ProjectEnvironment, ScheduleEnvironment  # noqa: F401
