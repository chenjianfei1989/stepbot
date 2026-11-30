"""选择命令行运行模式，并准备对话所需的组件。"""

import sys

from ..config import ConfigError
from ..conversation.chat import Conversation
from ..conversation.prompts import load_prompt_pack
from ..extensions.services import run_services
from ..knowledge.graph import GraphStore
from ..knowledge.memory import MemoryStore
from ..knowledge.retrieval.index import DocumentIndex
from ..model import ModelClient, ModelError
from ..scheduling.recurring import RecurringScheduler
from ..scheduling.scheduler import Scheduler
from ..scheduling.store import RecurringStore
from ..session import SessionError, SessionStore
from ..skills.local import LocalSkills
from ..tasks.dispatch import load_task_dispatch
from ..tasks.store import TaskStore
from ..tasks.worker import TaskQueue
from ..tools import ToolRegistry, workspace
from .admin import run_configuration, run_credentials
from .arguments import parse_args
from .background_jobs import run_background_jobs
from .diagnostics import run_diagnostics
from .terminal import read_once_question, run_interactive, run_once
from .worker_mode import run_worker


def _load_background_jobs(
    sessions: SessionStore, model: ModelClient, profile: str,
) -> tuple[RecurringScheduler, TaskQueue]:
    """让交互入口和常驻模式使用相同的 MySQL 记录和队列配置。"""
    recurring = RecurringScheduler(RecurringStore(sessions.cursor, workspace.WORKSPACE_ROOT))
    store = TaskStore(sessions.cursor, workspace.WORKSPACE_ROOT)
    return recurring, TaskQueue(store, model, profile, claim_task=load_task_dispatch(store))


def main() -> int:
    """准备所需资源，然后进入用户选择的启动模式。"""
    args = parse_args()
    # --diagnose 查看最近的运行日志，也可以按指定 ID 筛选。
    if args.diagnose is not None:
        return run_diagnostics(args.diagnose)
    # --credentials 在指定配置中列出凭据名称，或录入模型密钥和 MySQL 密码。
    if args.credentials:
        return run_credentials(args.credentials, args.profile)
    # --configure 在终端为指定配置创建或更新 .env 文件。
    if args.configure:
        return run_configuration(args.profile)
    # --browser 启动所选浏览器，进入浏览器测试命令行。
    if args.browser:
        from ..browser.browser_demo import run_browser_demo

        return run_browser_demo(args.browser)
    # --transcribe 在本机把音频转成文字，未指定模型目录时使用默认目录。
    if args.transcribe is not None:
        from ..audio import DEFAULT_MODEL_DIR, run_transcription

        return run_transcription(args.transcribe, args.audio_model or DEFAULT_MODEL_DIR)

    question: str | None = args.once
    if question is not None:
        try:
            question = read_once_question(question)
        except ConfigError as error:
            print(f"StepBot：{error}", file=sys.stderr)
            return 2
        except KeyboardInterrupt:
            return 130

    try:
        # 传入 --worker 时，常驻处理重复提醒和后台任务，无需等待用户输入。
        if args.worker:
            model = ModelClient.from_env(args.profile)
            recurring, task_queue = _load_background_jobs(SessionStore(), model, args.profile)
            return run_worker(workspace.WORKSPACE_ROOT, recurring, task_queue)

        # 从工作区加载配置选中的基础提示词和片段，未配置时返回空元组。
        prompt_sections = load_prompt_pack(workspace.WORKSPACE_ROOT)
        # 按指定配置初始化模型客户端，并加载该配置启用的工具。
        model = ModelClient.from_env(args.profile)
        tools = ToolRegistry.from_env(args.profile)
        # 初始化会话存储，并复用其 MySQL 连接配置来访问长期记忆和文档索引。
        sessions = SessionStore()
        memories = MemoryStore(sessions.cursor)
        documents = DocumentIndex(sessions.cursor, workspace.WORKSPACE_ROOT)
        # 初始化当前工作区的关系图谱，用于存储和查询实体之间的关系。
        graph = GraphStore(sessions.cursor, workspace.WORKSPACE_ROOT)
        # 准备一次性提醒调度器，交互模式还需要加载重复提醒和后台任务。
        scheduler = Scheduler()
        recurring = task_queue = None
        if question is None:
            recurring, task_queue = _load_background_jobs(sessions, model, args.profile)
        # 组装对话所需的依赖，并根据 --resume 决定是否恢复已有会话。
        conversation = Conversation(
            model, sessions, args.resume, tools, memories=memories, documents=documents, graph=graph,
            skills=LocalSkills(workspace.WORKSPACE_ROOT),
            prompt_sections=prompt_sections,
            scheduler=scheduler, recurring=recurring, task_queue=task_queue,
        )
        # 在对话期间运行扩展注册的服务，退出时由上下文管理器清理。
        with run_services(tools.extension_services):
            if question is not None:
                return run_once(conversation, question, tools_enabled=tools.enabled)
            # 能走到这里的是交互模式，重复提醒和后台任务队列应该已经初始化。
            assert recurring is not None and task_queue is not None
            # 进入交互模式前启动提醒和后台任务，退出时一并停止。
            with run_background_jobs(recurring, task_queue), scheduler.running():
                if args.tui:
                    from .tui import ChatApp

                    ChatApp(conversation, args.profile).run()
                    return 0
                # 未传入 --tui 时，进入普通命令行对话。
                return run_interactive(conversation, resumed=args.resume is not None)
    except (ConfigError, ModelError, SessionError) as error:
        print(f"StepBot：{error}", file=sys.stderr if args.worker or question is not None else sys.stdout)
        return 1
    except KeyboardInterrupt:
        return 130
