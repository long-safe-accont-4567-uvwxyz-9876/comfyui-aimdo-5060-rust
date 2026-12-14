//! Rust core for the replacement project.
//!
//! This crate implements the page policy and its tests without requiring a CUDA
//! SDK. The Windows CUDA VMM adapter is intentionally a separate layer. Keeping
//! policy independent makes eviction deterministic and testable before loading
//! nvcuda.dll. It is not yet a drop-in `aimdo.dll` ABI replacement.

use std::collections::{BTreeMap, VecDeque};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FaultResult {
    Resident,
    Loaded,
    OutOfMemory,
}

#[derive(Clone, Debug)]
struct Allocation {
    pages: usize,
    resident: Vec<bool>,
    pinned: Vec<bool>,
    last_used: u64,
}

#[derive(Debug)]
pub struct VramManager {
    budget_pages: usize,
    used_pages: usize,
    clock: u64,
    next_id: u64,
    allocations: BTreeMap<u64, Allocation>,
    lru: VecDeque<(u64, usize, u64)>,
}

impl VramManager {
    pub fn new(budget_bytes: u64, page_bytes: u64) -> Self {
        let page_bytes = page_bytes.max(1);
        Self {
            budget_pages: (budget_bytes / page_bytes) as usize,
            used_pages: 0,
            clock: 0,
            next_id: 1,
            allocations: BTreeMap::new(),
            lru: VecDeque::new(),
        }
    }

    pub fn allocate(&mut self, bytes: u64, page_bytes: u64) -> u64 {
        let pages = ((bytes + page_bytes - 1) / page_bytes).max(1) as usize;
        let id = self.next_id;
        self.next_id += 1;
        self.allocations.insert(id, Allocation {
            pages,
            resident: vec![false; pages],
            pinned: vec![false; pages],
            last_used: 0,
        });
        id
    }

    pub fn fault(&mut self, id: u64, first_page: usize, count: usize) -> FaultResult {
        let Some(allocation) = self.allocations.get(&id) else { return FaultResult::OutOfMemory; };
        if first_page >= allocation.pages { return FaultResult::OutOfMemory; }
        let end = (first_page + count).min(allocation.pages);
        let needed = (first_page..end).filter(|page| !allocation.resident[*page]).count();
        if needed > self.budget_pages.saturating_sub(self.used_pages) {
            let to_free = needed - self.budget_pages.saturating_sub(self.used_pages);
            self.evict(to_free);
        }
        if needed > self.budget_pages.saturating_sub(self.used_pages) { return FaultResult::OutOfMemory; }
        self.clock += 1;
        let allocation = self.allocations.get_mut(&id).expect("allocation exists");
        let mut loaded = false;
        for page in first_page..end {
            if !allocation.resident[page] {
                allocation.resident[page] = true;
                self.used_pages += 1;
                loaded = true;
            }
            allocation.last_used = self.clock;
            self.lru.push_back((id, page, self.clock));
        }
        if loaded { FaultResult::Loaded } else { FaultResult::Resident }
    }

    pub fn unpin(&mut self, id: u64, first_page: usize, count: usize) {
        if let Some(allocation) = self.allocations.get_mut(&id) {
            let end = (first_page + count).min(allocation.pages);
            for page in first_page..end { allocation.pinned[page] = false; }
        }
    }

    pub fn pin(&mut self, id: u64, first_page: usize, count: usize) {
        if let Some(allocation) = self.allocations.get_mut(&id) {
            let end = (first_page + count).min(allocation.pages);
            for page in first_page..end { allocation.pinned[page] = true; }
        }
    }

    pub fn residency(&self, id: u64) -> Option<Vec<bool>> {
        self.allocations.get(&id).map(|allocation| allocation.resident.clone())
    }

    pub fn used_pages(&self) -> usize { self.used_pages }

    fn evict(&mut self, mut pages: usize) {
        while pages > 0 {
            let Some((id, page, stamp)) = self.lru.pop_front() else { break; };
            let Some(allocation) = self.allocations.get_mut(&id) else { continue; };
            if allocation.last_used > stamp || page >= allocation.pages || !allocation.resident[page] || allocation.pinned[page] { continue; }
            allocation.resident[page] = false;
            self.used_pages = self.used_pages.saturating_sub(1);
            pages -= 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{FaultResult, VramManager};

    #[test]
    fn evicts_old_unpinned_pages_before_failing() {
        let mut manager = VramManager::new(2 * 32, 32);
        let first = manager.allocate(2 * 32, 32);
        let second = manager.allocate(32, 32);
        assert_eq!(manager.fault(first, 0, 1), FaultResult::Loaded);
        manager.unpin(first, 0, 1);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::Loaded);
        assert_eq!(manager.used_pages(), 2);
        assert_eq!(manager.residency(first).unwrap(), vec![false, false]);
    }

    #[test]
    fn pinned_pages_are_not_evicted() {
        let mut manager = VramManager::new(1 * 32, 32);
        let first = manager.allocate(32, 32);
        let second = manager.allocate(32, 32);
        assert_eq!(manager.fault(first, 0, 1), FaultResult::Loaded);
        manager.pin(first, 0, 1);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::OutOfMemory);
    }
}
