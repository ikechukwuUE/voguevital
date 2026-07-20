"""
Memory Manager for VogueVital Multi-Agent Medical System
Handles shared context, case memory, and conversation history for agent coordination
"""

from typing import Dict, Any, List, Optional
from datetime import datetime
import logging
import json
from pathlib import Path

logger = logging.getLogger(__name__)

class MedicalMemoryManager:
    """Manages shared memory and context for medical agents"""
    
    def __init__(self, storage_path: Optional[str] = None):
        """
        Initialize the memory manager
        
        Args:
            storage_path: Optional path for persistent storage of memories
        """
        self.storage_path = Path(storage_path) if storage_path else None
        self.case_context: Dict[str, Any] = {}
        self.conversation_history: List[Dict[str, Any]] = []
        self.agent_memories: Dict[str, Dict[str, Any]] = {}
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Load persistent storage if available
        if self.storage_path and self.storage_path.exists():
            self._load_memories()
        
        logger.info(f"MedicalMemoryManager initialized with session ID: {self.session_id}")
    
    def store_case_context(self, key: str, value: Any, agent_source: str = "system") -> None:
        """
        Store information in the shared case context
        
        Args:
            key: Identifier for the information
            value: The information to store
            agent_source: Which agent/source provided this information
        """
        self.case_context[key] = {
            "value": value,
            "timestamp": datetime.now().isoformat(),
            "source": agent_source
        }
        logger.debug(f"Stored case context: {key} from {agent_source}")
    
    def get_case_context(self, key: str, default: Any = None) -> Any:
        """
        Retrieve information from shared case context
        
        Args:
            key: Identifier for the information
            default: Default value if key not found
            
        Returns:
            The stored value or default
        """
        context_item = self.case_context.get(key)
        if context_item:
            return context_item["value"]
        return default
    
    def update_case_context(self, key: str, value: Any, agent_source: str = "system") -> None:
        """
        Update existing case context information
        
        Args:
            key: Identifier for the information to update
            value: New value
            agent_source: Which agent/source provided this update
        """
        if key in self.case_context:
            self.case_context[key].update({
                "value": value,
                "timestamp": datetime.now().isoformat(),
                "source": agent_source
            })
            logger.debug(f"Updated case context: {key} from {agent_source}")
        else:
            self.store_case_context(key, value, agent_source)
    
    def add_conversation_turn(self, agent_role: str, action: str, content: str, 
                            metadata: Optional[Dict[str, Any]] = None) -> None:
        """
        Add a turn to the conversation history
        
        Args:
            agent_role: Role of the agent taking the action
            action: Description of the action taken
            content: Content/result of the action
            metadata: Additional metadata about the turn
        """
        turn = {
            "timestamp": datetime.now().isoformat(),
            "agent_role": agent_role,
            "action": action,
            "content": content,
            "metadata": metadata or {},
            "session_id": self.session_id
        }
        self.conversation_history.append(turn)
        logger.debug(f"Added conversation turn: {agent_role} - {action}")
    
    def get_conversation_history(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Retrieve conversation history
        
        Args:
            limit: Maximum number of recent turns to return
            
        Returns:
            List of conversation turns
        """
        if limit:
            return self.conversation_history[-limit:]
        return self.conversation_history.copy()
    
    def store_agent_memory(self, agent_role: str, key: str, value: Any) -> None:
        """
        Store memory specific to an individual agent
        
        Args:
            agent_role: Role of the agent
            key: Identifier for the memory
            value: The memory content
        """
        if agent_role not in self.agent_memories:
            self.agent_memories[agent_role] = {}
        
        self.agent_memories[agent_role][key] = {
            "value": value,
            "timestamp": datetime.now().isoformat()
        }
        logger.debug(f"Stored agent memory for {agent_role}: {key}")
    
    def get_agent_memory(self, agent_role: str, key: str, default: Any = None) -> Any:
        """
        Retrieve memory specific to an individual agent
        
        Args:
            agent_role: Role of the agent
            key: Identifier for the memory
            default: Default value if key not found
            
        Returns:
            The stored memory value or default
        """
        agent_memory = self.agent_memories.get(agent_role, {})
        memory_item = agent_memory.get(key)
        if memory_item:
            return memory_item["value"]
        return default
    
    def clear_agent_memory(self, agent_role: str) -> None:
        """
        Clear memory for a specific agent
        
        Args:
            agent_role: Role of the agent whose memory to clear
        """
        if agent_role in self.agent_memories:
            del self.agent_memories[agent_role]
            logger.debug(f"Cleared memory for agent: {agent_role}")
    
    def get_case_summary(self) -> Dict[str, Any]:
        """
        Get a summary of the current case context
        
        Returns:
            Dictionary containing case summary
        """
        return {
            "session_id": self.session_id,
            "context_items": len(self.case_context),
            "conversation_turns": len(self.conversation_history),
            "agents_with_memory": list(self.agent_memories.keys()),
            "context_keys": list(self.case_context.keys()),
            "recent_activity": self.conversation_history[-5:] if self.conversation_history else []
        }
    
    def save_memories(self) -> None:
        """
        Save memories to persistent storage
        """
        if not self.storage_path:
            logger.warning("No storage path configured for memory persistence")
            return
        
        try:
            # Create directory if it doesn't exist
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Prepare data for serialization
            data = {
                "session_id": self.session_id,
                "case_context": self.case_context,
                "conversation_history": self.conversation_history,
                "agent_memories": self.agent_memories,
                "saved_at": datetime.now().isoformat()
            }
            
            # Save to file
            with open(self.storage_path, 'w') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"Memories saved to {self.storage_path}")
        except Exception as e:
            logger.error(f"Error saving memories: {str(e)}")
    
    def _load_memories(self) -> None:
        """
        Load memories from persistent storage
        """
        try:
            with open(self.storage_path, 'r') as f:
                data = json.load(f)
            
            self.session_id = data.get("session_id", self.session_id)
            self.case_context = data.get("case_context", {})
            self.conversation_history = data.get("conversation_history", [])
            self.agent_memories = data.get("agent_memories", {})
            
            logger.info(f"Memories loaded from {self.storage_path}")
        except Exception as e:
            logger.error(f"Error loading memories: {str(e)}")
            # Initialize with empty memories if load fails
            self.case_context = {}
            self.conversation_history = []
            self.agent_memories = {}
    
    def reset_session(self) -> None:
        """
        Reset the memory manager for a new session
        """
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.case_context = {}
        self.conversation_history = []
        self.agent_memories = {}
        logger.info(f"Memory manager reset for new session: {self.session_id}")

# Global memory manager instance
_memory_manager_instance = None

def get_memory_manager(storage_path: Optional[str] = None) -> MedicalMemoryManager:
    """
    Get or create the global memory manager instance
    
    Args:
        storage_path: Optional path for persistent storage
        
    Returns:
        MedicalMemoryManager: The global memory manager instance
    """
    global _memory_manager_instance
    if _memory_manager_instance is None:
        _memory_manager_instance = MedicalMemoryManager(storage_path=storage_path)
    return _memory_manager_instance

def reset_memory_manager() -> None:
    """
    Reset the global memory manager instance
    """
    global _memory_manager_instance
    if _memory_manager_instance is not None:
        _memory_manager_instance.reset_session()
    _memory_manager_instance = None

# Convenience functions for common memory operations
def store_case_info(key: str, value: Any, agent_source: str = "system") -> None:
    """Store information in shared case context"""
    manager = get_memory_manager()
    manager.store_case_context(key, value, agent_source)

def get_case_info(key: str, default: Any = None) -> Any:
    """Retrieve information from shared case context"""
    manager = get_memory_manager()
    return manager.get_case_context(key, default)

def add_to_conversation(agent_role: str, action: str, content: str, 
                       metadata: Optional[Dict[str, Any]] = None) -> None:
    """Add a turn to conversation history"""
    manager = get_memory_manager()
    manager.add_conversation_turn(agent_role, action, content, metadata)

def get_recent_conversation(limit: int = 10) -> List[Dict[str, Any]]:
    """Get recent conversation history"""
    manager = get_memory_manager()
    return manager.get_conversation_history(limit)
