import GetPut::*;
import Assert::*;
import Heap::*;
import BRAM::*;
import FIFOF::*;

typedef 7 PageShift;
Integer wordsInPage = 1 << valueOf(PageShift);
Integer pairsInPage = 1 << (valueOf(PageShift) - 1);
typedef TSub#(SizeOf#(Addr), PageShift) PageIdWidth;

typedef struct {
    Bit#(PageIdWidth) value;
} PageId deriving (Bits, FShow, Eq, Ord);

function PageId pageId(Bit#(PageIdWidth) value);
    return PageId { value: value };
endfunction

function PairAddr pageIdToPairAddr(PageId page);
    return pairAddr(zeroExtend(page.value) << (valueOf(PageShift) - 1));
endfunction

PageId pageIdInvalid = pageId('1);

typedef struct {
    Bit#(PageShift) value;
} PageOffset deriving (Bits, FShow, Eq, Ord);

function PageOffset pageOffset(Bit#(PageShift) value);
    return PageOffset { value: value };
endfunction

interface PageAlloc;
    method Action alloc;
    method ActionValue#(PageId) allocPage;

    method Action free(PageId page);
endinterface

typedef enum {
    Idle,
    ReadWait
} State deriving (Bits, Eq);

module mkPageAlloc#(Heap heap)(PageAlloc);
    Reg#(PageId) nextClean <- mkReg(pageId(0));
    Reg#(PageId) freeHead <- mkReg(pageIdInvalid);
    Reg#(PageId) freeCount <- mkReg(pageId(0));
    Reg#(State) state <- mkReg(Idle);
    FIFOF#(PageId) allocPageOut <- mkSizedFIFOF(4);

    rule allocDone (state == ReadWait);
        let nextPage <- heap.even.portA.response.get;
        allocPageOut.enq(freeHead);
        freeHead <= pageId(truncate(nextPage.value));
        freeCount <= pageId(freeCount.value - 1);
        state <= Idle;
    endrule

    method Action alloc if (state == Idle);
        if (freeCount == pageId(0)) begin
            // bump allocate
            dynamicAssert(nextClean != pageIdInvalid, "alloc: OOM"); // TODO

            nextClean <= pageId(nextClean.value + 1);
            allocPageOut.enq(nextClean);
        end else begin
            // reallocate from free list
            // - nextPage <- heap[addr(freeHead)]
            // - freeHead <= nextPage; return old `freeHead`
            dynamicAssert(freeHead != pageIdInvalid, "alloc: free head is invalid"); // TODO

            heap.even.portA.request.put(BRAMRequest {
                write: False,
                responseOnWrite: False,
                address: pageIdToPairAddr(freeHead),
                datain: word(0)
            });
            state <= ReadWait;
        end
    endmethod

    method ActionValue#(PageId) allocPage;
        let page = allocPageOut.first;
        allocPageOut.deq;
        return page;
    endmethod

    method Action free(PageId page) if (state == Idle);
        dynamicAssert(page != pageIdInvalid, "free: cannot free invalid page");
        dynamicAssert(freeCount < pageIdInvalid, "free: freeing too many pages");

        // - heap[addr(freeHead)] <= freeHead
        //   addr(freeHead) is always even
        // - freeHead = page

        heap.even.portA.request.put(BRAMRequest {
            write: True,
            responseOnWrite: False,
            address: pageIdToPairAddr(page),
            datain: word(zeroExtend(freeHead.value))
        });
        freeHead <= page;
        freeCount <= pageId(freeCount.value + 1);
    endmethod
endmodule
